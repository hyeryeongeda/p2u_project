using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Globalization;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Models.Diagram;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Drawings;
using frontend.Services.Navigation;
using frontend.Services.Storage;
using frontend.Services.Users;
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
    private readonly IDrawingAccessGrantService _drawingAccessGrantService;
    private readonly IUserDirectoryService _userDirectoryService;
    private readonly IDrawingResultService? _drawingResultService;
    private readonly RelayCommand _saveCommand;
    private readonly AsyncRelayCommand _confirmReviewProceedCommand;
    private readonly AsyncRelayCommand _confirmEditTitleCommand;
    private readonly AsyncRelayCommand _loadRawResultJsonCommand;
    private readonly RelayCommand _createDrawingShareCommand;
    private readonly RelayCommand _toggleShareRequestPanelCommand;
    private readonly AsyncRelayCommand _loadShareCandidatesCommand;
    private readonly AsyncRelayCommand _searchShareCandidatesCommand;
    private readonly AsyncRelayCommand _reloadShareCandidatesCommand;
    private readonly RelayCommand _submitSelectedShareRequestsCommand;
    private readonly RelayCommand<SharedUserListItem> _revokeShareCommand;
    private readonly RelayCommand<DrawingShareParticipant> _cancelShareRequestCommand;
    private readonly RelayCommand _confirmRevokeShareCommand;
    private readonly RelayCommand _cancelRevokeShareCommand;
    private readonly RelayCommand _copyRawResultJsonCommand;
    private readonly RelayCommand _enterDiagramFullScreenCommand;
    private readonly RelayCommand _exitDiagramFullScreenCommand;
    private readonly RelayCommand _toggleDiagramFullScreenCommand;
    private DiagramRendererViewModel? _diagramRenderer;
    private bool _isEditingTitle;
    private bool _isUpdatingTitle;
    private string _editedTitle = string.Empty;
    private string _drawingTitleOverride = string.Empty;
    private string _drawingImageSaveStatusMessage = string.Empty;
    private string _drawingImageSaveErrorMessage = string.Empty;
    private bool _isReviewProceedConfirmationVisible;
    private string _rawResultJson = string.Empty;
    private string _rawResultJsonStatusMessage = string.Empty;
    private string _rawResultJsonErrorMessage = string.Empty;
    private bool _isRawResultJsonPanelVisible;
    private bool _isLoadingRawResultJson;
    private string _sharePanelStatusMessage = string.Empty;
    private string _sharePanelErrorMessage = string.Empty;
    private string _shareDurationDaysText = string.Empty;
    private string _shareCandidateSearchKeyword = string.Empty;
    private bool _isLoadingSharedUsers;
    private bool _isShareRequestPanelOpen;
    private bool _isLoadingShareCandidates;
    private SharedUserListItem? _pendingRevokeShareItem;
    private IReadOnlyList<DrawingAccessGrantItem> _currentDrawingGrants = Array.Empty<DrawingAccessGrantItem>();
    // 마지막 GetShareCandidates API 호출이 반환한 원본 행 수(필터 전).
    // ShareCandidatesDiagnosticMessage 에서 빈 목록 사유를 구체적으로 안내하기 위해 보관한다.
    private int _lastShareCandidateRawCount = -1;
    // 마지막 호출이 반환한 raw role 문자열 목록. 필터에서 전원 차단됐을 때
    // "어떤 값이 와서 매칭이 안 되는지" 사용자에게 그대로 노출해 디버깅에 활용한다.
    private IReadOnlyList<string> _lastShareCandidateRawRoles = Array.Empty<string>();
    private double _zoomLevel = 1.0;
    private bool _isDiagramFullScreen;
    private DiagramBackgroundMode _selectedDiagramBackgroundMode = DiagramBackgroundMode.Default;
    private AccessDenialReason _accessDenialReason = AccessDenialReason.None;

    public ResultReviewViewModel(
        AppSession session,
        INavigationService navigationService,
        IAuthTokenProvider authTokenProvider,
        IResultStorageService resultStorageService,
        IDrawingAccessGrantService drawingAccessGrantService,
        IUserDirectoryService userDirectoryService,
        IDrawingResultService? drawingResultService = null)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _resultStorageService = resultStorageService ?? throw new ArgumentNullException(nameof(resultStorageService));
        _drawingAccessGrantService = drawingAccessGrantService ?? throw new ArgumentNullException(nameof(drawingAccessGrantService));
        _userDirectoryService = userDirectoryService ?? throw new ArgumentNullException(nameof(userDirectoryService));
        _drawingResultService = drawingResultService;

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);
        RecognizedObjects = new ObservableCollection<ResultObjectListItem>();
        RecognizedConnections = new ObservableCollection<ResultConnectionListItem>();
        SharedUsers = new ObservableCollection<SharedUserListItem>();
        ShareCandidates = new ObservableCollection<ShareCandidateUserViewModel>();
        ShareParticipants = new ObservableCollection<DrawingShareParticipant>();
        DiagramBackgroundModes =
        [
            new DiagramBackgroundModeOption(DiagramBackgroundMode.Default, "Default"),
            new DiagramBackgroundModeOption(DiagramBackgroundMode.Light, "Light"),
            new DiagramBackgroundModeOption(DiagramBackgroundMode.PresentationDark, "High contrast")
        ];

        GoToDashboardCommand = new RelayCommand(() => _navigationService.NavigateTo<HomeViewModel>(clearHistory: true));
        GoToUploadCommand = new RelayCommand(() => _navigationService.NavigateTo<UploadViewModel>());
        ConfirmAccessDeniedCommand = new RelayCommand(ConfirmAccessDenied);
        _saveCommand = new RelayCommand(ShowReviewProceedConfirmation, () => CanCheckAutoSaveStatus);
        SaveCommand = _saveCommand;
        _confirmReviewProceedCommand = new AsyncRelayCommand(SaveAsync, () => CanCheckAutoSaveStatus);
        ConfirmReviewProceedCommand = _confirmReviewProceedCommand;
        CancelReviewProceedCommand = new RelayCommand(CancelReviewProceedConfirmation);
        ExportCommand = new RelayCommand(Export);
        _loadRawResultJsonCommand = new AsyncRelayCommand(() => LoadRawResultJsonAsync(), () => !IsLoadingRawResultJson);
        LoadRawResultJsonCommand = _loadRawResultJsonCommand;
        CloseRawResultJsonCommand = new RelayCommand(CloseRawResultJsonPanel);
        _copyRawResultJsonCommand = new RelayCommand(CopyRawResultJson, () => HasRawResultJson);
        CopyRawResultJsonCommand = _copyRawResultJsonCommand;

        StartEditTitleCommand = new RelayCommand(StartEditTitle);
        _confirmEditTitleCommand = new AsyncRelayCommand(ConfirmEditTitleAsync, CanConfirmEditTitle);
        ConfirmEditTitleCommand = _confirmEditTitleCommand;
        CancelEditTitleCommand = new RelayCommand(CancelEditTitle);

        ZoomInCommand = new RelayCommand(() => DiagramRenderer?.ZoomIn());
        ZoomOutCommand = new RelayCommand(() => DiagramRenderer?.ZoomOut());
        ResetZoomCommand = new RelayCommand(() => DiagramRenderer?.ResetToFit());
        RotateDiagram90Command = new RelayCommand(() => SetDiagramRotation(90d));
        RotateDiagram180Command = new RelayCommand(() => SetDiagramRotation(180d));
        RotateDiagram270Command = new RelayCommand(() => SetDiagramRotation(270d));
        RotateDiagramClockwiseCommand = new RelayCommand(RotateDiagramClockwise, () => HasDiagramRenderer);
        ResetDiagramRotationCommand = new RelayCommand(ResetDiagramRotation);
        _enterDiagramFullScreenCommand = new RelayCommand(EnterDiagramFullScreen, CanEnterDiagramFullScreen);
        EnterDiagramFullScreenCommand = _enterDiagramFullScreenCommand;
        _exitDiagramFullScreenCommand = new RelayCommand(ExitDiagramFullScreen, () => IsDiagramFullScreen);
        ExitDiagramFullScreenCommand = _exitDiagramFullScreenCommand;
        _toggleDiagramFullScreenCommand = new RelayCommand(ToggleDiagramFullScreen, CanToggleDiagramFullScreen);
        ToggleDiagramFullScreenCommand = _toggleDiagramFullScreenCommand;

        _createDrawingShareCommand = new RelayCommand(
            () => _ = SubmitSelectedShareRequestsAsync(),
            () => CanCreateDrawingShare);
        CreateDrawingShareCommand = _createDrawingShareCommand;
        _toggleShareRequestPanelCommand = new RelayCommand(ToggleShareRequestPanel, () => CanCreateDrawingShare);
        ToggleShareRequestPanelCommand = _toggleShareRequestPanelCommand;
        _loadShareCandidatesCommand = new AsyncRelayCommand(() => LoadShareCandidatesAsync(), () => CanLoadShareCandidates);
        LoadShareCandidatesCommand = _loadShareCandidatesCommand;
        _searchShareCandidatesCommand = new AsyncRelayCommand(() => LoadShareCandidatesAsync(), () => CanLoadShareCandidates);
        SearchShareCandidatesCommand = _searchShareCandidatesCommand;
        // 수동 재시도: 진단 메시지 옆에 노출되는 '다시 불러오기' 버튼이 호출한다.
        // CanLoadShareCandidates 가 false 여도 IsLoadingShareCandidates 만 아니면 시도하도록 별도 명령으로 분리.
        _reloadShareCandidatesCommand = new AsyncRelayCommand(
            () => LoadShareCandidatesAsync(),
            () => !IsLoadingShareCandidates);
        ReloadShareCandidatesCommand = _reloadShareCandidatesCommand;
        _submitSelectedShareRequestsCommand = new RelayCommand(
            () => _ = SubmitSelectedShareRequestsAsync(),
            () => CanCreateDrawingShare);
        SubmitSelectedShareRequestsCommand = _submitSelectedShareRequestsCommand;

        _revokeShareCommand = new RelayCommand<SharedUserListItem>(
            ShowRevokeShareConfirmation,
            CanStartRevokeShare);
        RevokeShareCommand = _revokeShareCommand;

        _cancelShareRequestCommand = new RelayCommand<DrawingShareParticipant>(
            participant => _ = CancelShareRequestAsync(participant),
            CanCancelShareRequest);
        CancelShareRequestCommand = _cancelShareRequestCommand;

        _confirmRevokeShareCommand = new RelayCommand(
            () => _ = ConfirmRevokeShareAsync(),
            () => IsConfirmingShareRevoke && !IsLoadingSharedUsers);
        ConfirmRevokeShareCommand = _confirmRevokeShareCommand;

        _cancelRevokeShareCommand = new RelayCommand(
            CancelRevokeShareConfirmation,
            () => IsConfirmingShareRevoke && !IsLoadingSharedUsers);
        CancelRevokeShareCommand = _cancelRevokeShareCommand;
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

            string? fromItem = Session.Workflow.CurrentDrawingItem?.Title;
            if (!string.IsNullOrWhiteSpace(fromItem))
            {
                return fromItem;
            }

            string? fromFile = Session.Workflow.SelectedDrawingFile?.FileName;
            return string.IsNullOrWhiteSpace(fromFile) ? "(이름 없음)" : fromFile;
        }
    }

    public bool IsEditingTitle
    {
        get => _isEditingTitle;
        private set
        {
            if (SetProperty(ref _isEditingTitle, value))
            {
                _confirmEditTitleCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string EditedTitle
    {
        get => _editedTitle;
        set
        {
            if (SetProperty(ref _editedTitle, value))
            {
                _confirmEditTitleCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public bool IsUpdatingTitle
    {
        get => _isUpdatingTitle;
        private set
        {
            if (SetProperty(ref _isUpdatingTitle, value))
            {
                _confirmEditTitleCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string DisplayUploadDate => Session.Workflow.CurrentDrawingItem?.DisplayCreatedDate ?? "-";

    public string DisplayModifiedDate => Session.Workflow.CurrentDrawingItem?.DisplayModifiedDate ?? "-";

    public string DrawingStatusLabel => ResolveDrawingStatusLabel();

    public string DisplayFileName
    {
        get
        {
            string? fromFile = Session.Workflow.SelectedDrawingFile?.FileName;
            if (!string.IsNullOrWhiteSpace(fromFile))
            {
                return fromFile;
            }

            string? fromScene = Session.Workflow.CurrentDrawingItem?.SceneFileName;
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

    public bool IsRotation0Selected => IsDiagramRotationSelected(0d);

    public bool IsRotation90Selected => IsDiagramRotationSelected(90d);

    public bool IsRotation180Selected => IsDiagramRotationSelected(180d);

    public bool IsRotation270Selected => IsDiagramRotationSelected(270d);

    public IReadOnlyList<DiagramBackgroundModeOption> DiagramBackgroundModes { get; }

    public DiagramBackgroundMode SelectedDiagramBackgroundMode
    {
        get => _selectedDiagramBackgroundMode;
        set
        {
            if (SetProperty(ref _selectedDiagramBackgroundMode, value))
            {
                DiagramRenderer?.SetBackgroundMode(value);
                OnPropertyChanged(nameof(SelectedDiagramBackgroundModeLabel));
            }
        }
    }

    public string SelectedDiagramBackgroundModeLabel => DiagramBackgroundModes
        .FirstOrDefault(item => item.Mode == SelectedDiagramBackgroundMode)?.DisplayName
        ?? "Default";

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
            OnPropertyChanged(nameof(HasDiagramRenderer));
            OnPropertyChanged(nameof(DiagramAspectRatio));
            NotifyRotationSelectionChanged();
            _toggleDiagramFullScreenCommand.RaiseCanExecuteChanged();
            (RotateDiagramClockwiseCommand as RelayCommand)?.RaiseCanExecuteChanged();
            _enterDiagramFullScreenCommand.RaiseCanExecuteChanged();

            if (!HasDiagramRenderer)
            {
                IsDiagramFullScreen = false;
            }
        }
    }

    public bool HasDiagramRenderer => DiagramRenderer is not null;

    public bool IsDiagramFullScreen
    {
        get => _isDiagramFullScreen;
        private set
        {
            if (SetProperty(ref _isDiagramFullScreen, value))
            {
                _enterDiagramFullScreenCommand.RaiseCanExecuteChanged();
                _exitDiagramFullScreenCommand.RaiseCanExecuteChanged();
                _toggleDiagramFullScreenCommand.RaiseCanExecuteChanged();
                OnPropertyChanged(nameof(FullScreenToggleIcon));
                OnPropertyChanged(nameof(FullScreenToggleToolTip));
            }
        }
    }

    public string FullScreenToggleIcon => IsDiagramFullScreen ? "\uE73F" : "\uE740";

    public string FullScreenToggleToolTip => IsDiagramFullScreen
        ? "\uC804\uCCB4\uD654\uBA74 \uC885\uB8CC"
        : "\uC804\uCCB4\uD654\uBA74";

    /// <summary>
    /// 도면 scene/page의 가로/세로 비율. 호스트 컨테이너의 동적 높이 계산에 사용된다.
    /// 도면이 없을 경우 16:9로 폴백한다.
    /// </summary>
    // Host sizing follows the scene/page ratio; renderer fit/reset still uses content bounds.
    public double DiagramAspectRatio => DiagramRenderer?.SceneAspectRatio ?? (16d / 9d);

    public bool HasScenePayload => Session.Analysis.AnalysisResult?.DiagramScene is not null;

    public bool HasDiagramContent => HasDisplayableDiagramScene(Session.Analysis.AnalysisResult?.DiagramScene);

    public bool HasOverallEmptyResult => Session.Analysis.AnalysisResult is not null
        && !HasDiagramContent
        && !HasRecognizedObjects
        && !HasRecognizedConnections;

    public bool HasParseFailureNotice => HasRecoverableParseWarning(Session.Analysis.AnalysisResult)
        || RecognizedConnections.Any(item => item.HasParsingIssue);

    public bool HasNoSceneNotice => Session.Analysis.AnalysisResult is not null
        && !HasOverallEmptyResult
        && !HasScenePayload;

    public bool HasEndpointResolutionNotice => RecognizedConnections.Any(item => item.HasEndpointFallback);

    public bool HasPartialResultNotice => Session.Analysis.AnalysisResult is not null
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

    public bool IsSaving => Session.Save.IsSaving;

    public bool HasAutoSavedResult => Session.Analysis.AnalysisResult is not null
        && !string.IsNullOrWhiteSpace(Session.Analysis.AnalysisResult.DrawingId);

    public string SaveButtonLabel => Session.Save.IsSaving
        ? "상태 확인 중..."
        : HasSuccessfulSave
            ? "자동 저장 확인됨"
            : "자동 저장 상태 확인";

    public string SaveStatusMessage
    {
        get
        {
            if (Session.Analysis.AnalysisResult is null)
            {
                return "확인할 분석 결과가 없습니다. 다시 업로드 후 분석을 진행해 주세요.";
            }

            if (!HasAutoSavedResult)
            {
                return "서버 자동 저장 참조를 확인할 수 없습니다. 결과 목록에서 다시 진입하거나 새로 분석해 주세요.";
            }

            return "분석 결과는 서버에 자동 저장되었습니다.";
        }
    }

    public bool HasSavingStatus => Session.Save.IsSaving && !string.IsNullOrWhiteSpace(SaveStatusMessage);

    public string SaveErrorMessage => Session.Notifications.ErrorMessage;

    public bool HasSaveErrorMessage => !string.IsNullOrWhiteSpace(SaveErrorMessage);

    public bool HasSuccessfulSave => HasAutoSavedResult || Session.Save.SaveResult?.IsSuccess == true;

    public string SaveResultMessage => HasSuccessfulSave
        ? Session.Save.SaveResult?.Message ?? "별도 저장 요청 없이 결과 목록에서 다시 확인할 수 있습니다. 도면 이미지 저장은 PNG 파일 다운로드만 수행합니다."
        : "분석 완료 후 결과가 준비되면 서버 자동 저장 상태가 표시됩니다.";

    public string SavedAtLabel => HasSuccessfulSave
        ? Session.Save.SaveResult?.SavedAt?.ToString("yyyy-MM-dd HH:mm:ss") ?? "서버 기록 기준"
        : string.Empty;

    public string StorageReference => HasSuccessfulSave
        ? Session.Save.SaveResult?.StorageReference ?? $"drawing:{Session.Analysis.AnalysisResult?.DrawingId}"
        : string.Empty;

    public bool HasStorageReference => !string.IsNullOrWhiteSpace(StorageReference);

    public bool HasSaveFeedback => HasSavingStatus || HasSuccessfulSave || HasSaveErrorMessage;

    public bool ShouldShowResultReviewStatusCard =>
        Session.Analysis.AnalysisResult is null || HasOverallEmptyResult;

    public string ResultReviewStatusTitle
    {
        get
        {
            if (Session.Analysis.AnalysisResult is null)
            {
                return "분석 결과 없음";
            }

            if (HasOverallEmptyResult)
            {
                return "표시할 결과 없음";
            }


            return "결과 검토 가능";
        }
    }

    public string ResultReviewStatusMessage
    {
        get
        {
            if (Session.Analysis.AnalysisResult is null)
            {
                return "분석 결과가 없어 P&ID를 표시할 수 없습니다. 다시 업로드 후 분석을 진행해 주세요.";
            }

            if (HasOverallEmptyResult)
            {
                return "분석은 완료되었지만 표시할 객체나 연결 관계가 없습니다. 다른 도면으로 다시 업로드 후 분석해 주세요.";
            }


            return "결과를 확인한 뒤 도면 이미지를 PNG로 저장할 수 있습니다. 서버 결과는 자동 저장되어 결과 목록에서 다시 열 수 있습니다.";
        }
    }

    public bool CanCheckAutoSaveStatus => Session.Analysis.AnalysisResult is not null && !Session.Save.IsSaving;

    public bool IsReviewProceedConfirmationVisible
    {
        get => _isReviewProceedConfirmationVisible;
        private set => SetProperty(ref _isReviewProceedConfirmationVisible, value);
    }

    /// <summary>
    /// 도면 접근 거부 사유. <see cref="NotifyAccessDenied(System.Net.HttpStatusCode)"/> 또는
    /// <see cref="NotifyAccessDenied(AccessDenialReason)"/>를 통해 설정되며, None 이 아닌 동안
    /// 중앙 안내 팝업이 노출되고 도면 캔버스는 숨겨진다.
    /// </summary>
    public AccessDenialReason AccessDenialReason
    {
        get => _accessDenialReason;
        private set
        {
            if (SetProperty(ref _accessDenialReason, value))
            {
                OnPropertyChanged(nameof(IsAccessDeniedDialogVisible));
                OnPropertyChanged(nameof(IsDiagramHostVisible));
                OnPropertyChanged(nameof(AccessDeniedTitle));
                OnPropertyChanged(nameof(AccessDeniedMessage));
                _enterDiagramFullScreenCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public bool IsAccessDeniedDialogVisible => _accessDenialReason != AccessDenialReason.None;

    /// <summary>
    /// 도면 캔버스 영역을 화면에 노출해도 되는지 여부. 권한 거부 상태에서는 캔버스를 즉시 숨긴다.
    /// </summary>
    public bool IsDiagramHostVisible => !IsAccessDeniedDialogVisible;

    public string AccessDeniedTitle => _accessDenialReason switch
    {
        AccessDenialReason.NoPermission => "접근 권한이 없습니다",
        AccessDenialReason.Expired => "권한이 만료되었습니다",
        _ => string.Empty
    };

    public string AccessDeniedMessage => _accessDenialReason switch
    {
        AccessDenialReason.NoPermission =>
            "이 도면을 조회할 수 있는 권한이 없습니다.\n도면 소유자에게 공유 요청을 보내거나,\n대시보드에서 다른 도면을 선택해 주세요.",
        AccessDenialReason.Expired =>
            "도면에 대한 접근 권한이 만료되었거나\n로그인 세션이 유효하지 않습니다.\n대시보드로 이동해 다시 확인해 주세요.",
        _ => string.Empty
    };

    public string AccessDeniedPrimaryButtonLabel => "확인";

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

    public bool IsRawResultJsonPanelVisible
    {
        get => _isRawResultJsonPanelVisible;
        private set => SetProperty(ref _isRawResultJsonPanelVisible, value);
    }

    public bool IsLoadingRawResultJson
    {
        get => _isLoadingRawResultJson;
        private set
        {
            if (SetProperty(ref _isLoadingRawResultJson, value))
            {
                OnPropertyChanged(nameof(RawResultJsonButtonLabel));
                _loadRawResultJsonCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string RawResultJson
    {
        get => _rawResultJson;
        private set
        {
            if (SetProperty(ref _rawResultJson, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(HasRawResultJson));
                _copyRawResultJsonCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public bool HasRawResultJson => !string.IsNullOrWhiteSpace(RawResultJson);

    public string RawResultJsonStatusMessage
    {
        get => _rawResultJsonStatusMessage;
        private set
        {
            if (SetProperty(ref _rawResultJsonStatusMessage, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(HasRawResultJsonStatusMessage));
            }
        }
    }

    public bool HasRawResultJsonStatusMessage => !string.IsNullOrWhiteSpace(RawResultJsonStatusMessage);

    public string RawResultJsonErrorMessage
    {
        get => _rawResultJsonErrorMessage;
        private set
        {
            if (SetProperty(ref _rawResultJsonErrorMessage, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(HasRawResultJsonErrorMessage));
            }
        }
    }

    public bool HasRawResultJsonErrorMessage => !string.IsNullOrWhiteSpace(RawResultJsonErrorMessage);

    public string RawResultJsonButtonLabel => IsLoadingRawResultJson
        ? "원본 JSON 불러오는 중..."
        : "원본 JSON 보기";

    public IReadOnlyList<ReviewIssue> ReviewIssues => Session.Analysis.AnalysisResult?.ReviewIssues ?? Array.Empty<ReviewIssue>();

    public bool HasReviewIssues => ReviewIssues.Count > 0;

    public ObservableCollection<ResultObjectListItem> RecognizedObjects { get; }

    public ObservableCollection<ResultConnectionListItem> RecognizedConnections { get; }

    public bool HasRecognizedObjects => RecognizedObjects.Count > 0;

    public bool HasRecognizedConnections => RecognizedConnections.Count > 0;

    public ObservableCollection<SharedUserListItem> SharedUsers { get; }

    public bool HasSharedUsers => SharedUsers.Count > 0;

    /// <summary>
    /// 도면 공유 박스 좌측 '공유 현황' 영역에 표시되는 통합 리스트.
    /// 소유자 + 승인된 공유 사용자 + 본인이 보낸 승인 대기 요청을 한 컬렉션으로 묶는다.
    /// </summary>
    public ObservableCollection<DrawingShareParticipant> ShareParticipants { get; }

    public bool HasShareParticipants => ShareParticipants.Count > 0;

    public int ShareParticipantsCount => ShareParticipants.Count;

    public string ShareParticipantsCountText => ShareParticipants.Count.ToString(CultureInfo.InvariantCulture);

    public ObservableCollection<ShareCandidateUserViewModel> ShareCandidates { get; }

    public bool HasShareCandidates => ShareCandidates.Count > 0;

    public bool HasNoShareCandidates => !IsLoadingShareCandidates && ShareCandidates.Count == 0;

    /// <summary>
    /// 후보 패널이 비어 있을 때 사용자에게 노출할 진단 메시지.
    /// 패널 자체는 항상 표시되므로, 어느 단계에서 막혔는지 한 줄로 보여 준다.
    /// (도면 미선택 / 도면 소유자가 아님 / 부서 정보 없음 / API 응답 비어 있음 / role 필터에 모두 걸러짐 / 정상 후보 있음)
    /// </summary>
    public string ShareCandidatesDiagnosticMessage
    {
        get
        {
            if (IsLoadingShareCandidates)
            {
                return "팀원 목록을 불러오는 중입니다.";
            }

            // 본인이 소유자가 아니면 백엔드 호출 자체를 건너뛴다(요청 권한 없음).
            if (!IsCurrentDrawingOwner)
            {
                return "도면 소유자만 공유를 요청할 수 있습니다.";
            }

            if (string.IsNullOrWhiteSpace(Session.Auth.DepartmentId))
            {
                return "사용자 부서 정보가 아직 도착하지 않아 팀원 목록을 가져올 수 없습니다. 잠시 후 자동으로 다시 시도합니다.";
            }

            if (HasShareCandidates)
            {
                return string.Empty;
            }

            // 비어 있을 때, 마지막 백엔드 호출 결과로 사유를 구체화한다.
            if (_lastShareCandidateRawCount == 0)
            {
                return "같은 팀에 등록된 팀원이 없습니다. (백엔드에서 0건 응답)";
            }

            // 필터 차단 시 백엔드 role 원본 값을 함께 노출 — 어떤 문자열이 와서 매칭이 안 되는지 즉시 확인.
            string rolesDump = _lastShareCandidateRawRoles.Count == 0
                ? "(role 값 비어 있음)"
                : string.Join(", ", _lastShareCandidateRawRoles.Select(r => string.IsNullOrWhiteSpace(r) ? "(빈값)" : r));
            return $"팀원 {_lastShareCandidateRawCount}명을 받았지만 공유 가능한 권한(엔지니어)으로 매칭되는 사용자가 없습니다. " +
                   $"백엔드 role: [{rolesDump}]";
        }
    }

    public bool HasShareCandidatesDiagnosticMessage =>
        !string.IsNullOrWhiteSpace(ShareCandidatesDiagnosticMessage);

    public int SelectedShareCandidateCount => ShareCandidates.Count(item => item.IsSelected);

    public string SelectedShareCandidateCountText => $"{SelectedShareCandidateCount}명 선택";

    public string ShareDurationDaysText
    {
        get => _shareDurationDaysText;
        set
        {
            if (SetProperty(ref _shareDurationDaysText, value ?? string.Empty))
            {
                _createDrawingShareCommand.RaiseCanExecuteChanged();
                _submitSelectedShareRequestsCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string ShareCandidateSearchKeyword
    {
        get => _shareCandidateSearchKeyword;
        set => SetProperty(ref _shareCandidateSearchKeyword, value ?? string.Empty);
    }

    public bool IsShareRequestPanelOpen
    {
        get => _isShareRequestPanelOpen;
        private set
        {
            if (SetProperty(ref _isShareRequestPanelOpen, value))
            {
                OnPropertyChanged(nameof(ShareRequestPanelButtonText));
            }
        }
    }

    public string ShareRequestPanelButtonText => IsShareRequestPanelOpen
        ? "공유 요청 닫기"
        : "도면 공유 요청";

    public bool IsLoadingShareCandidates
    {
        get => _isLoadingShareCandidates;
        private set
        {
            if (SetProperty(ref _isLoadingShareCandidates, value))
            {
                OnPropertyChanged(nameof(HasNoShareCandidates));
                RaiseSharePanelStateChanged();
            }
        }
    }

    public bool IsLoadingSharedUsers
    {
        get => _isLoadingSharedUsers;
        private set
        {
            if (SetProperty(ref _isLoadingSharedUsers, value))
            {
                RaiseSharePanelStateChanged();
            }
        }
    }

    public string SharePanelStatusMessage
    {
        get => _sharePanelStatusMessage;
        private set
        {
            if (SetProperty(ref _sharePanelStatusMessage, value))
            {
                OnPropertyChanged(nameof(HasSharePanelStatusMessage));
            }
        }
    }

    public bool HasSharePanelStatusMessage => !string.IsNullOrWhiteSpace(SharePanelStatusMessage);

    public string SharePanelErrorMessage
    {
        get => _sharePanelErrorMessage;
        private set
        {
            if (SetProperty(ref _sharePanelErrorMessage, value))
            {
                OnPropertyChanged(nameof(HasSharePanelErrorMessage));
            }
        }
    }

    public bool HasSharePanelErrorMessage => !string.IsNullOrWhiteSpace(SharePanelErrorMessage);

    public bool IsCurrentDrawingOwner => IsCurrentUserOwnerOf(Session.Workflow.CurrentDrawingItem);

    public bool CanManageCurrentDrawingShare =>
        IsCurrentDrawingOwner || Session.Auth.Permissions.CanManageDrawingAccess;

    public bool CanCreateDrawingShare =>
        _drawingAccessGrantService.SupportsMutations
        && !IsLoadingSharedUsers
        && !IsLoadingShareCandidates
        && IsCurrentDrawingOwner;

    public bool CanLoadShareCandidates =>
        CanCreateDrawingShare;

    public bool CanRevokeDrawingShare =>
        _drawingAccessGrantService.SupportsMutations
        && CanManageCurrentDrawingShare
        && Session.Auth.Permissions.CanManageDrawingAccess;

    public bool CanViewDrawingSharePanel =>
        (Session.Analysis.AnalysisResult is not null || Session.Workflow.CurrentDrawingItem is not null)
        && CanManageCurrentDrawingShare;

    public bool IsConfirmingShareRevoke => _pendingRevokeShareItem is not null;

    public string PendingRevokeShareTitle => "공유 권한 회수";

    public string PendingRevokeShareMessage => "이 사용자의 도면 접근 권한을 회수합니다. 회수 후에는 다시 공유 요청을 승인해야 접근할 수 있습니다.";

    public string PendingRevokeShareSummary =>
        _pendingRevokeShareItem is null
            ? string.Empty
            : $"{_pendingRevokeShareItem.DisplayUserName} · {_pendingRevokeShareItem.DisplayMeta}";

    public string PendingRevokeSharePrimaryText => "회수";

    public ICommand GoToDashboardCommand { get; }
    public ICommand GoToUploadCommand { get; }
    public ICommand ConfirmAccessDeniedCommand { get; }
    public ICommand SaveCommand { get; }
    public ICommand ConfirmReviewProceedCommand { get; }
    public ICommand CancelReviewProceedCommand { get; }
    public ICommand ExportCommand { get; }
    public ICommand LoadRawResultJsonCommand { get; }
    public ICommand CloseRawResultJsonCommand { get; }
    public ICommand CopyRawResultJsonCommand { get; }
    public ICommand StartEditTitleCommand { get; }
    public ICommand ConfirmEditTitleCommand { get; }
    public ICommand CancelEditTitleCommand { get; }
    public ICommand ZoomInCommand { get; }
    public ICommand ZoomOutCommand { get; }
    public ICommand ResetZoomCommand { get; }
    public ICommand RotateDiagram90Command { get; }
    public ICommand RotateDiagram180Command { get; }
    public ICommand RotateDiagram270Command { get; }
    public ICommand RotateDiagramClockwiseCommand { get; }
    public ICommand ResetDiagramRotationCommand { get; }
    public ICommand EnterDiagramFullScreenCommand { get; }
    public ICommand ExitDiagramFullScreenCommand { get; }
    public ICommand ToggleDiagramFullScreenCommand { get; }
    public ICommand CreateDrawingShareCommand { get; }
    public ICommand ToggleShareRequestPanelCommand { get; }
    public ICommand LoadShareCandidatesCommand { get; }
    public ICommand SearchShareCandidatesCommand { get; }
    public ICommand ReloadShareCandidatesCommand { get; }
    public ICommand SubmitSelectedShareRequestsCommand { get; }
    public ICommand RevokeShareCommand { get; }
    public ICommand CancelShareRequestCommand { get; }
    public ICommand ConfirmRevokeShareCommand { get; }
    public ICommand CancelRevokeShareCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.Workflow.NavigateTo(WorkflowStep.ResultReview);
        UserMenu.Refresh();
        ClearDrawingImageSaveFeedback();
        IsReviewProceedConfirmationVisible = false;
        IsDiagramFullScreen = false;
        ClearRevokeShareConfirmation();
        // 권한 거부 안내는 진입 시점에는 초기화한다. 호출 측에서 진입 직후
        // NotifyAccessDenied(...) 를 호출해 401/403 결과를 다시 설정할 수 있다.
        ClearAccessDenied();

        if (Session.Analysis.AnalysisResult is null)
        {
            Session.Notifications.SetStatus("표시할 분석 결과가 없습니다. 다시 업로드 후 분석을 진행해 주세요.");
            Session.Notifications.SetError("분석 결과가 준비되지 않았습니다.");
            RefreshDiagramRenderer();
            RefreshResultCollections();
            _ = RefreshSharedUsersAsync();
            RaiseSaveStateChanged();
            return;
        }

        RefreshDiagramRenderer();
        RefreshResultCollections();
        _ = RefreshSharedUsersAsync();
        Session.Notifications.SetStatus("화면 상세 화면을 불러왔습니다.");
        Session.Notifications.ClearError();

        RaiseResultMetadataChanged();
        RaiseResultStateChanged();
        RaiseSaveStateChanged();
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(AnalysisState.AnalysisResult))
        {
            ClearDrawingImageSaveFeedback();
            ClearRawResultJson();
            RaiseResultMetadataChanged();
            RefreshResultCollections();
            _ = RefreshSharedUsersAsync();
            RefreshDiagramRenderer();
            OnPropertyChanged(nameof(HasDiagramRenderer));
            RaiseSaveStateChanged();
        }

        if (e.PropertyName == nameof(WorkflowState.CurrentDrawingItem))
        {
            ClearDrawingImageSaveFeedback();
            ClearRawResultJson();
            _drawingTitleOverride = string.Empty;
            OnPropertyChanged(nameof(DrawingTitle));
            OnPropertyChanged(nameof(DisplayUploadDate));
            OnPropertyChanged(nameof(DisplayModifiedDate));
            OnPropertyChanged(nameof(DrawingStatusLabel));
            OnPropertyChanged(nameof(DisplayFileName));
            OnPropertyChanged(nameof(DiagramHeadline));
            // 도면이 바뀌면 IsCurrentDrawingOwner 도 새로 평가되어야 한다.
            // RefreshSharedUsersAsync 가 종료 후 자동으로 LoadShareCandidatesAsync 도 트리거한다.
            _ = RefreshSharedUsersAsync();
        }

        if (e.PropertyName == nameof(WorkflowState.SelectedDrawingFile))
        {
            OnPropertyChanged(nameof(DisplayFileName));
            OnPropertyChanged(nameof(DrawingTitle));
        }

        if (e.PropertyName is nameof(AnalysisState.AnalysisStage)
            or nameof(AnalysisState.AnalysisProgress))
        {
            OnPropertyChanged(nameof(DrawingStatusLabel));
        }

        if (e.PropertyName is nameof(NotificationState.StatusMessage)
            or nameof(NotificationState.ErrorMessage)
            or nameof(SaveState.SaveResult)
            or nameof(SaveState.IsSaving))
        {
            RaiseSaveStateChanged();
        }

        if (e.PropertyName is nameof(AuthState.CurrentUserRole)
            or nameof(AuthState.CurrentUserId)
            or nameof(AuthState.DepartmentId))
        {
            if (!CanRevokeDrawingShare)
            {
                ClearRevokeShareConfirmation();
            }

            RaiseSharePanelStateChanged();

            // /api/v1/users/me 가 늦게 도착해 DepartmentId 가 뒤늦게 채워지는 경우,
            // 결과 검토 화면 진입 시점에는 DepartmentId 가 비어 있어 후보 조회가 막혀 있었을 수 있다.
            // 부서 정보가 갱신되면 다시 후보를 로드한다.
            if (e.PropertyName == nameof(AuthState.DepartmentId)
                && !string.IsNullOrWhiteSpace(Session.Auth.DepartmentId)
                && CanCreateDrawingShare)
            {
                Debug.WriteLine($"[ResultReview] DepartmentId arrived ('{Session.Auth.DepartmentId}'), retrying ShareCandidates load.");
                _ = LoadShareCandidatesAsync();
            }
        }
    }

    private void StartEditTitle()
    {
        EditedTitle = DrawingTitle;
        IsEditingTitle = true;
    }

    private bool CanConfirmEditTitle()
    {
        return IsEditingTitle
            && !IsUpdatingTitle
            && !string.IsNullOrWhiteSpace(EditedTitle);
    }

    private async Task ConfirmEditTitleAsync()
    {
        string trimmed = (EditedTitle ?? string.Empty).Trim();
        if (string.IsNullOrWhiteSpace(trimmed))
        {
            IsEditingTitle = false;
            return;
        }

        IsUpdatingTitle = true;
        try
        {
            string updatedTitle = trimmed;
            string drawingId = ResolveCurrentDrawingId();
            if (_drawingResultService is not null && !string.IsNullOrWhiteSpace(drawingId))
            {
                using CancellationTokenSource cts = new(TimeSpan.FromSeconds(20));
                updatedTitle = await _drawingResultService.UpdateDrawingTitleAsync(
                    drawingId,
                    trimmed,
                    cts.Token);
            }

            _drawingTitleOverride = string.IsNullOrWhiteSpace(updatedTitle) ? trimmed : updatedTitle.Trim();
            IsEditingTitle = false;
            OnPropertyChanged(nameof(DrawingTitle));
            OnPropertyChanged(nameof(DiagramHeadline));
            Session.Notifications.SetStatus("\uB3C4\uBA74 \uC774\uB984\uC744 \uC218\uC815\uD588\uC2B5\uB2C8\uB2E4.");
        }
        catch (Exception ex)
        {
            Session.Notifications.SetError($"\uB3C4\uBA74 \uC774\uB984\uC744 \uC218\uC815\uD560 \uC218 \uC5C6\uC2B5\uB2C8\uB2E4. {ex.Message}");
        }
        finally
        {
            IsUpdatingTitle = false;
        }
        Session.Notifications.SetStatus("화면 이름을 변경했습니다. (로컬 표시)");
    }
    private void CancelEditTitle()
    {
        IsEditingTitle = false;
        EditedTitle = string.Empty;
    }

    private string ResolveCurrentDrawingId()
    {
        string? fromResult = Session.Analysis.AnalysisResult?.DrawingId;
        if (!string.IsNullOrWhiteSpace(fromResult))
        {
            return fromResult.Trim();
        }

        string? fromItem = Session.Workflow.CurrentDrawingItem?.Id;
        return string.IsNullOrWhiteSpace(fromItem) ? string.Empty : fromItem.Trim();
    }

    private void Export()
    {
        Session.Notifications.SetStatus("내보내기 기능은 추후 제공될 예정입니다.");
    }

    private bool CanEnterDiagramFullScreen()
    {
        return HasDiagramRenderer && IsDiagramHostVisible && !IsDiagramFullScreen;
    }

    private bool CanToggleDiagramFullScreen()
    {
        return HasDiagramRenderer && IsDiagramHostVisible;
    }

    private void EnterDiagramFullScreen()
    {
        if (!CanEnterDiagramFullScreen())
        {
            return;
        }

        IsDiagramFullScreen = true;
    }

    private void ToggleDiagramFullScreen()
    {
        if (!CanToggleDiagramFullScreen())
        {
            return;
        }

        IsDiagramFullScreen = !IsDiagramFullScreen;
    }

    private void SetDiagramRotation(double angle)
    {
        DiagramRenderer?.SetRotationAngle(angle);
    }

    private void RotateDiagramClockwise()
    {
        if (DiagramRenderer is null)
        {
            return;
        }

        double nextAngle = (Math.Round(DiagramRenderer.RotationAngle / 90d) * 90d + 90d) % 360d;
        DiagramRenderer.SetRotationAngle(nextAngle);
    }

    private void ResetDiagramRotation()
    {
        DiagramRenderer?.ResetRotation();
    }

    private void ExitDiagramFullScreen()
    {
        if (!IsDiagramFullScreen)
        {
            return;
        }

        IsDiagramFullScreen = false;
    }

    /// <summary>
    /// 도면 로딩/조회 호출이 401/403 으로 실패했을 때 호출. 사유에 따라 중앙 안내 팝업을 띄우고
    /// 도면 캔버스를 숨긴다. <see cref="ConfirmAccessDeniedCommand"/> 가 눌리면 대시보드로 이동한다.
    /// </summary>
    public void NotifyAccessDenied(System.Net.HttpStatusCode statusCode)
    {
        AccessDenialReason reason = statusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => AccessDenialReason.Expired,
            System.Net.HttpStatusCode.Forbidden => AccessDenialReason.NoPermission,
            _ => AccessDenialReason.None
        };

        NotifyAccessDenied(reason);
    }

    /// <summary>
    /// 명시적인 사유로 권한 거부 팝업을 노출한다. <see cref="AccessDenialReason.None"/> 을 전달하면
    /// 팝업을 닫고 캔버스를 다시 노출시킨다.
    /// </summary>
    public void NotifyAccessDenied(AccessDenialReason reason)
    {
        AccessDenialReason = reason;

        if (reason != AccessDenialReason.None)
        {
            // 도면 렌더러를 즉시 정리해 캔버스를 숨기고, 사용자에게는 안내 팝업만 노출한다.
            DiagramRenderer = null;
        }
    }

    /// <summary>
    /// 권한 거부 팝업을 닫고 정상 상태로 되돌린다.
    /// </summary>
    public void ClearAccessDenied()
    {
        AccessDenialReason = AccessDenialReason.None;
    }

    private void ConfirmAccessDenied()
    {
        AccessDenialReason = AccessDenialReason.None;
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    public string GetDefaultDrawingImageFileName()
    {
        return GetDefaultDrawingExportFileName(".png");
    }

    public string GetDefaultDrawingExportFileName(string extension)
    {
        string? sourceFileName = FirstNotEmpty(
            Session.Workflow.SelectedDrawingFile?.FileName,
            Session.Workflow.CurrentDrawingItem?.FileName,
            Session.Workflow.CurrentDrawingItem?.SourceFile);
        string normalizedExtension = NormalizeExportExtension(extension);

        if (!string.IsNullOrWhiteSpace(sourceFileName))
        {
            string baseName = Path.GetFileNameWithoutExtension(sourceFileName.Trim());
            return $"{SanitizeFileName(baseName)}-result{normalizedExtension}";
        }

        string drawingId = FirstNotEmpty(
            Session.Analysis.AnalysisResult?.DrawingId,
            Session.Workflow.CurrentDrawingItem?.Id) ?? "drawing";

        return $"pid-result-{SanitizeFileName(drawingId)}{normalizedExtension}";
    }

    public void NotifyDrawingImageSaveUnavailable()
    {
        DrawingImageSaveStatusMessage = string.Empty;
        DrawingImageSaveErrorMessage = "도면 렌더링이 완료된 뒤 다시 시도해 주세요.";
    }

    public void NotifyDrawingImageSaveCanceled()
    {
        DrawingImageSaveStatusMessage = "도면 파일 저장을 취소했습니다.";
        DrawingImageSaveErrorMessage = string.Empty;
    }

    public void NotifyDrawingImageSaveSucceeded(string filePath)
    {
        string fileName = Path.GetFileName(filePath);
        DrawingImageSaveStatusMessage = $"{fileName} 파일로 도면을 저장했습니다.";
        DrawingImageSaveErrorMessage = string.Empty;
    }

    public void NotifyDrawingImageSaveFailed()
    {
        DrawingImageSaveStatusMessage = string.Empty;
        DrawingImageSaveErrorMessage = "도면 파일 저장에 실패했습니다. 저장 위치를 확인한 뒤 다시 시도해 주세요.";
    }

    private void ClearDrawingImageSaveFeedback()
    {
        DrawingImageSaveStatusMessage = string.Empty;
        DrawingImageSaveErrorMessage = string.Empty;
    }

    private void ClearRawResultJson()
    {
        RawResultJson = string.Empty;
        RawResultJsonStatusMessage = string.Empty;
        RawResultJsonErrorMessage = string.Empty;
        IsRawResultJsonPanelVisible = false;
    }

    public async Task<bool> EnsureRawResultJsonLoadedAsync()
    {
        if (HasRawResultJson)
        {
            return true;
        }

        await LoadRawResultJsonAsync(showPanel: false);
        return HasRawResultJson;
    }

    private async Task LoadRawResultJsonAsync(bool showPanel = true)
    {
        if (showPanel)
        {
            IsRawResultJsonPanelVisible = true;
        }
        RawResultJsonStatusMessage = "분석 결과 원본 JSON을 확인합니다.";
        RawResultJsonErrorMessage = string.Empty;

        string? drawingId = ResolveServerDrawingId("raw-json-download");
        if (string.IsNullOrWhiteSpace(drawingId))
        {
            RenderDiagnosticsLogger.LogDrawingIdTrace(
                nameof(ResultReviewViewModel),
                "raw-json-download-blocked",
                ("AnalysisResult.DrawingId", Session.Analysis.AnalysisResult?.DrawingId),
                ("CurrentDrawingItem.Id", Session.Workflow.CurrentDrawingItem?.Id),
                ("SaveResult.StorageReference", Session.Save.SaveResult?.StorageReference));
            RawResultJson = string.Empty;
            RawResultJsonStatusMessage = string.Empty;
            RawResultJsonErrorMessage = "원본 JSON을 불러올 수 없습니다. 분석 결과가 아직 준비되지 않았습니다.";
            return;
        }

        if (_drawingResultService is null)
        {
            RawResultJson = string.Empty;
            RawResultJsonStatusMessage = string.Empty;
            RawResultJsonErrorMessage = "원본 JSON을 불러올 수 없습니다. 실제 API 연결 상태에서 다시 시도해 주세요.";
            return;
        }

        IsLoadingRawResultJson = true;

        try
        {
            RenderDiagnosticsLogger.LogDrawingIdTrace(
                nameof(ResultReviewViewModel),
                "raw-json-download-request",
                ("resolvedDrawingId", drawingId),
                ("AnalysisResult.DrawingId", Session.Analysis.AnalysisResult?.DrawingId),
                ("CurrentDrawingItem.Id", Session.Workflow.CurrentDrawingItem?.Id));
            string rawJson = await _drawingResultService.GetRawAnalysisResultJsonAsync(
                drawingId,
                CancellationToken.None);

            RawResultJson = FormatJsonForDisplay(rawJson);
            RawResultJsonStatusMessage = "원본 JSON을 불러왔습니다.";
            RawResultJsonErrorMessage = string.Empty;
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultReview] Raw result JSON load failed: {ex}");
            RawResultJson = string.Empty;
            RawResultJsonStatusMessage = string.Empty;
            RawResultJsonErrorMessage = BuildRawResultJsonErrorMessage(ex);
        }
        finally
        {
            IsLoadingRawResultJson = false;
        }
    }

    private void CloseRawResultJsonPanel()
    {
        IsRawResultJsonPanelVisible = false;
    }

    private void CopyRawResultJson()
    {
        if (!HasRawResultJson)
        {
            RawResultJsonStatusMessage = string.Empty;
            RawResultJsonErrorMessage = "복사할 원본 JSON이 없습니다.";
            return;
        }

        try
        {
            Clipboard.SetText(RawResultJson);
            RawResultJsonStatusMessage = "원본 JSON을 클립보드에 복사했습니다.";
            RawResultJsonErrorMessage = string.Empty;
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultReview] Raw result JSON copy failed: {ex}");
            RawResultJsonStatusMessage = string.Empty;
            RawResultJsonErrorMessage = "원본 JSON을 복사하지 못했습니다.";
        }
    }

    private async Task SaveAsync()
    {
        IsReviewProceedConfirmationVisible = false;
        await ResultSaveWorkflow.ExecuteAsync(Session, _resultStorageService, CancellationToken.None);
    }

    private void ShowReviewProceedConfirmation()
    {
        if (Session.Analysis.AnalysisResult is null)
        {
            Session.Notifications.SetStatus("확인할 분석 결과가 없습니다. 다시 업로드 후 분석을 진행해 주세요.");
            Session.Notifications.SetError("분석 결과가 준비되지 않았습니다.");
            RaiseSaveStateChanged();
            return;
        }

        IsReviewProceedConfirmationVisible = true;
        Session.Notifications.SetStatus("결과를 확인한 뒤 자동 저장 상태 확인을 진행해 주세요.");
        Session.Notifications.ClearError();
    }

    private void CancelReviewProceedConfirmation()
    {
        IsReviewProceedConfirmationVisible = false;
        Session.Notifications.SetStatus("자동 저장 상태 확인을 취소했습니다.");
    }

    private void RaiseResultMetadataChanged()
    {
        OnPropertyChanged(nameof(DrawingTitle));
        OnPropertyChanged(nameof(DisplayUploadDate));
        OnPropertyChanged(nameof(DisplayModifiedDate));
        OnPropertyChanged(nameof(DrawingStatusLabel));
        OnPropertyChanged(nameof(DisplayFileName));
        OnPropertyChanged(nameof(DiagramHeadline));
        OnPropertyChanged(nameof(ReviewIssues));
        OnPropertyChanged(nameof(HasReviewIssues));
        RaiseResultStateChanged();
    }

    private string ResolveDrawingStatusLabel()
    {
        string? status = NormalizeText(Session.Workflow.CurrentDrawingItem?.Status);
        if (!string.IsNullOrWhiteSpace(status))
        {
            if (Session.Analysis.AnalysisResult is not null
                && HasDiagramContent
                && IsActiveDrawingStatus(status))
            {
                return "P&ID 생성 완료";
            }

            return MapDrawingStatusLabel(status);
        }

        return Session.Analysis.AnalysisStage switch
        {
            AnalysisProgressStage.Completed => "분석 완료",
            AnalysisProgressStage.Failed => "분석 실패",
            AnalysisProgressStage.Uploading
                or AnalysisProgressStage.RequestingAnalysis
                or AnalysisProgressStage.Analyzing
                or AnalysisProgressStage.LoadingResult => "분석 중",
            AnalysisProgressStage.Preparing when Session.Analysis.AnalysisProgress > 0 => "분석 중",
            _ when Session.Analysis.AnalysisResult is not null => "분석 완료",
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
        OnPropertyChanged(nameof(CanCheckAutoSaveStatus));
        _saveCommand.RaiseCanExecuteChanged();
        _confirmReviewProceedCommand.RaiseCanExecuteChanged();
    }

    private void RefreshDiagramRenderer()
    {
        if (IsAccessDeniedDialogVisible)
        {
            // 접근 권한 안내 팝업이 표시되는 동안에는 어떤 경우에도 도면을 그리지 않는다.
            DiagramRenderer = null;
            OnPropertyChanged(nameof(HasDiagramRenderer));
            RaiseResultStateChanged();
            return;
        }

        if (Session.Analysis.AnalysisResult?.DiagramScene is { } scene
            && HasDisplayableDiagramScene(scene))
        {
            RenderDiagnosticsLogger.LogRendererBinding("ResultReviewViewModel", scene);
            DiagramRendererViewModel renderer = new(scene);
            renderer.SetBackgroundMode(SelectedDiagramBackgroundMode);
            DiagramRenderer = renderer;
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

        if (string.Equals(e.PropertyName, nameof(DiagramRendererViewModel.RotationAngle), StringComparison.Ordinal)
            || string.Equals(e.PropertyName, nameof(DiagramRendererViewModel.SceneAspectRatio), StringComparison.Ordinal)
            || string.Equals(e.PropertyName, nameof(DiagramRendererViewModel.ContentAspectRatio), StringComparison.Ordinal))
        {
            OnPropertyChanged(nameof(DiagramAspectRatio));
            NotifyRotationSelectionChanged();
        }
    }

    private bool IsDiagramRotationSelected(double angle)
    {
        if (DiagramRenderer is null)
        {
            return false;
        }

        double normalized = DiagramRenderer.RotationAngle % 360d;
        if (normalized < 0d)
        {
            normalized += 360d;
        }

        return Math.Abs(normalized - angle) < 0.1d;
    }

    private void NotifyRotationSelectionChanged()
    {
        OnPropertyChanged(nameof(IsRotation0Selected));
        OnPropertyChanged(nameof(IsRotation90Selected));
        OnPropertyChanged(nameof(IsRotation180Selected));
        OnPropertyChanged(nameof(IsRotation270Selected));
    }

    private void RefreshResultCollections()
    {
        RecognizedObjects.Clear();
        RecognizedConnections.Clear();

        AnalysisResult? result = Session.Analysis.AnalysisResult;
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

        RaiseResultCollectionStateChanged();
    }

    private async Task RefreshSharedUsersAsync()
    {
        SharedUsers.Clear();
        ShareParticipants.Clear();
        _currentDrawingGrants = Array.Empty<DrawingAccessGrantItem>();
        SharePanelStatusMessage = string.Empty;
        SharePanelErrorMessage = string.Empty;

        if (!CanManageCurrentDrawingShare)
        {
            RebuildShareParticipants(Array.Empty<DrawingAccessGrantItem>());
            RaiseSharePanelStateChanged();
            return;
        }

        string? drawingId = FirstNotEmpty(Session.Workflow.CurrentDrawingItem?.Id, Session.Analysis.AnalysisResult?.DrawingId);
        if (string.IsNullOrWhiteSpace(drawingId))
        {
            SharePanelStatusMessage = "공유 목록을 조회할 도면 ID가 없습니다.";
            RebuildShareParticipants(Array.Empty<DrawingAccessGrantItem>());
            RaiseSharePanelStateChanged();
            return;
        }

        IsLoadingSharedUsers = true;
        bool grantsLoaded = false;
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(10));
            IReadOnlyList<DrawingAccessGrantItem> grants =
                await _drawingAccessGrantService.GetDrawingGrantsAsync(drawingId, cts.Token);
            _currentDrawingGrants = grants;

            foreach (SharedUserListItem item in grants.Select(MapSharedUserItem))
            {
                SharedUsers.Add(item);
            }

            RebuildShareParticipants(grants);
            SharePanelStatusMessage = string.Empty;
            grantsLoaded = true;
        }
        catch (OperationCanceledException)
        {
            SharePanelErrorMessage = "공유 목록 조회 시간이 초과되었습니다.";
            RebuildShareParticipants(Array.Empty<DrawingAccessGrantItem>());
        }
        catch (Exception ex)
        {
            SharePanelErrorMessage = BuildSharePanelLoadErrorMessage(ex);
            RebuildShareParticipants(Array.Empty<DrawingAccessGrantItem>());
        }
        finally
        {
            IsLoadingSharedUsers = false;
            RaiseSharePanelStateChanged();
        }

        // 도면 공유 박스의 우측 '공유 요청' 영역은 항상 노출되므로,
        // 공유 현황 갱신이 끝난 뒤(=IsLoadingSharedUsers 해제 후)에 후보 목록도 함께 새로고침한다.
        // (finally 안에서 호출하면 IsLoadingSharedUsers 가 true 라 CanCreateDrawingShare 가 항상 false 가 됨)
        if (grantsLoaded && CanCreateDrawingShare)
        {
            await LoadShareCandidatesAsync();
        }
    }

    /// <summary>
    /// 도면 공유 박스의 '공유 현황' 통합 리스트를 다시 구성한다.
    /// 첫 항목은 소유자, 그 다음 승인된 공유 사용자, 마지막으로 본인이 요청한 승인 대기 항목을 배치한다.
    /// </summary>
    private void RebuildShareParticipants(IReadOnlyList<DrawingAccessGrantItem> grants)
    {
        ShareParticipants.Clear();

        string? currentUserId = Session.Auth.CurrentUserId?.Trim();

        // 1) 임시 리스트에 (소유자 → 승인 → 대기) 순서로 모은다.
        List<DrawingShareParticipant> buffer = new();

        DrawingShareParticipant? ownerParticipant = BuildOwnerParticipant(currentUserId);
        if (ownerParticipant is not null)
        {
            buffer.Add(ownerParticipant);
        }

        foreach (DrawingAccessGrantItem grant in grants
                     .Where(g => string.Equals(g.Status, "APPROVED", StringComparison.OrdinalIgnoreCase))
                     .OrderBy(g => g.ApprovedAt ?? g.CreatedAt))
        {
            buffer.Add(BuildApprovedParticipant(grant, currentUserId));
        }

        foreach (DrawingAccessGrantItem grant in grants
                     .Where(g =>
                         (string.Equals(g.Status, "PENDING_LEAD", StringComparison.OrdinalIgnoreCase)
                          || string.Equals(g.Status, "PENDING_CHIEF", StringComparison.OrdinalIgnoreCase)))
                     .OrderBy(g => g.CreatedAt))
        {
            buffer.Add(BuildPendingParticipant(grant, currentUserId));
        }

        // 2) 본인(IsCurrentUser)을 최상단으로 끌어올린다. 본인이 여러 자리(소유자 + 다른 grant)에 있다면
        //    소유자 항목만 유지하기 위해 처음 만나는 본인 1건만 핀하고 동일 UserId 중복은 제거한다.
        DrawingShareParticipant? selfPin = buffer.FirstOrDefault(p => p.IsCurrentUser);
        if (selfPin is not null)
        {
            buffer.Remove(selfPin);
            // 동일 사용자 ID 가 다른 status 로 한 번 더 들어와 있으면 중복 제거 (Owner+Approved 동시 등).
            buffer.RemoveAll(p =>
                !string.IsNullOrWhiteSpace(p.UserId)
                && !string.IsNullOrWhiteSpace(selfPin.UserId)
                && string.Equals(p.UserId.Trim(), selfPin.UserId.Trim(), StringComparison.OrdinalIgnoreCase));
            buffer.Insert(0, selfPin);
        }

        foreach (DrawingShareParticipant participant in buffer)
        {
            ShareParticipants.Add(participant);
        }
    }

    private DrawingShareParticipant? BuildOwnerParticipant(string? currentUserId)
    {
        DrawingListItem? drawing = Session.Workflow.CurrentDrawingItem;
        if (drawing is null)
        {
            return null;
        }

        bool isMe = !string.IsNullOrWhiteSpace(drawing.OwnerId)
                    && !string.IsNullOrWhiteSpace(currentUserId)
                    && string.Equals(drawing.OwnerId.Trim(), currentUserId.Trim(), StringComparison.OrdinalIgnoreCase);

        string displayName = isMe
            ? FirstNonEmpty(Session.Auth.CurrentUserName, drawing.OwnerName, "현재 사용자")
            : FirstNonEmpty(drawing.OwnerName, "소유자 정보 없음");

        string departmentName = FirstNonEmpty(drawing.DepartmentName, isMe ? Session.Auth.DepartmentName : null);

        return new DrawingShareParticipant
        {
            Kind = DrawingShareParticipant.ParticipantKind.Owner,
            UserId = NormalizeText(drawing.OwnerId) ?? string.Empty,
            DisplayName = displayName,
            DepartmentName = departmentName,
            IsCurrentUser = isMe,
            AvatarText = ResolveAvatarInitial(displayName),
            SubtitleSuffix = string.Empty,
            CanCancel = false
        };
    }

    private DrawingShareParticipant BuildApprovedParticipant(DrawingAccessGrantItem grant, string? currentUserId)
    {
        string displayName = ResolveGranteeDisplayName(grant);
        string department = FirstNonEmpty(grant.GranteeDepartmentName, "부서 정보 없음");
        DateTime referenceTime = grant.ApprovedAt ?? grant.CreatedAt;
        string relative = FormatRelativeTime(referenceTime);

        bool isMe = !string.IsNullOrWhiteSpace(grant.GranteeUserId)
                    && !string.IsNullOrWhiteSpace(currentUserId)
                    && string.Equals(grant.GranteeUserId.Trim(), currentUserId.Trim(), StringComparison.OrdinalIgnoreCase);

        return new DrawingShareParticipant
        {
            Kind = DrawingShareParticipant.ParticipantKind.Approved,
            GrantId = grant.Id,
            UserId = NormalizeText(grant.GranteeUserId) ?? string.Empty,
            DisplayName = displayName,
            DepartmentName = department,
            IsCurrentUser = isMe,
            AvatarText = ResolveAvatarInitial(displayName),
            SubtitleSuffix = relative,
            CanCancel = false
        };
    }

    private DrawingShareParticipant BuildPendingParticipant(DrawingAccessGrantItem grant, string? currentUserId)
    {
        string displayName = ResolveGranteeDisplayName(grant);
        string department = FirstNonEmpty(grant.GranteeDepartmentName, "부서 정보 없음");

        string requesterName = string.Empty;
        if (!string.IsNullOrWhiteSpace(grant.RequestedBy)
            && !string.IsNullOrWhiteSpace(currentUserId)
            && string.Equals(grant.RequestedBy.Trim(), currentUserId.Trim(), StringComparison.OrdinalIgnoreCase))
        {
            requesterName = FirstNonEmpty(Session.Auth.CurrentUserName, "내 요청");
        }

        string relative = FormatRelativeTime(grant.CreatedAt);

        // 승인 단계(부서장/상위)에 따라 라벨을 다르게 표시한다.
        string approverLabel = string.Equals(grant.Status, "PENDING_CHIEF", StringComparison.OrdinalIgnoreCase)
            ? "상위 승인 대기"
            : "부서장 승인 대기";

        // SubtitleSuffix: "{요청자} 요청 · {시점} · {승인자 단계}"
        string suffix = string.Join(" · ", new[]
        {
            string.IsNullOrWhiteSpace(requesterName) ? null : $"{requesterName} 요청",
            string.IsNullOrWhiteSpace(relative) ? null : relative,
            approverLabel
        }.Where(part => !string.IsNullOrWhiteSpace(part)));

        bool canCancel = _drawingAccessGrantService.SupportsMutations
                         && !string.IsNullOrWhiteSpace(grant.Id)
                         && (IsCurrentDrawingOwner
                             || (!string.IsNullOrWhiteSpace(grant.RequestedBy)
                                 && !string.IsNullOrWhiteSpace(currentUserId)
                                 && string.Equals(grant.RequestedBy.Trim(), currentUserId.Trim(), StringComparison.OrdinalIgnoreCase)));

        bool isMe = !string.IsNullOrWhiteSpace(grant.GranteeUserId)
                    && !string.IsNullOrWhiteSpace(currentUserId)
                    && string.Equals(grant.GranteeUserId.Trim(), currentUserId.Trim(), StringComparison.OrdinalIgnoreCase);

        return new DrawingShareParticipant
        {
            Kind = DrawingShareParticipant.ParticipantKind.Pending,
            GrantId = grant.Id,
            UserId = NormalizeText(grant.GranteeUserId) ?? string.Empty,
            DisplayName = displayName,
            DepartmentName = department,
            IsCurrentUser = isMe,
            AvatarText = ResolveAvatarInitial(displayName),
            SubtitleSuffix = suffix,
            CanCancel = canCancel
        };
    }

    /// <summary>
    /// grant 항목에 표시할 사용자 이름을 결정한다.
    /// 의도적으로 departmentName/role 을 폴백 후보에서 제외한다 — 사용자 이름 자리에
    /// 부서명("공정기술팀")이 노출되는 회귀를 막기 위함.
    /// 백엔드가 grantee 이름을 응답에 누락한 경우, 호출 측에서 ShareCandidates 로 보완하거나
    /// "사용자 정보 없음" 안전 폴백을 사용한다.
    /// </summary>
    private string ResolveGranteeDisplayName(DrawingAccessGrantItem grant)
    {
        string resolved = UserDisplayName.Resolve(
            displayName: grant.GranteeDisplayName,
            name: grant.GranteeName,
            email: grant.GranteeEmail);

        if (!string.Equals(resolved, UserDisplayName.UnknownUser, StringComparison.Ordinal))
        {
            return resolved;
        }

        // grant 응답에 이름 필드가 모두 비어 있는 경우 — 같은 도면의 후보 목록에서 UserId 로 역추적.
        // (방금 공유 요청을 보낸 직후 ShareCandidates 컬렉션에 후보가 그대로 남아 있는 케이스)
        string? userId = NormalizeText(grant.GranteeUserId);
        if (!string.IsNullOrWhiteSpace(userId))
        {
            ShareCandidateUserViewModel? matched = ShareCandidates.FirstOrDefault(c =>
                !string.IsNullOrWhiteSpace(c.UserId)
                && string.Equals(c.UserId.Trim(), userId, StringComparison.OrdinalIgnoreCase));

            if (matched is not null && !string.IsNullOrWhiteSpace(matched.DisplayName))
            {
                return matched.DisplayName;
            }
        }

        return "사용자 정보 없음";
    }

    private static string ResolveAvatarInitial(string? source)
    {
        string trimmed = source?.Trim() ?? string.Empty;
        if (string.IsNullOrEmpty(trimmed))
        {
            return "?";
        }

        // 한국어 이름의 경우 일반적으로 성씨 한 글자.
        return trimmed.Substring(0, 1).ToUpper(CultureInfo.CurrentCulture);
    }

    private static string FormatRelativeTime(DateTime timestamp)
    {
        if (timestamp == default)
        {
            return string.Empty;
        }

        DateTime now = DateTime.UtcNow;
        DateTime utcTimestamp = timestamp.Kind == DateTimeKind.Utc
            ? timestamp
            : timestamp.ToUniversalTime();
        TimeSpan diff = now - utcTimestamp;

        if (diff.TotalSeconds < 60)
        {
            return "방금";
        }
        if (diff.TotalMinutes < 60)
        {
            return $"{(int)diff.TotalMinutes}분 전";
        }
        if (diff.TotalHours < 24)
        {
            return $"{(int)diff.TotalHours}시간 전";
        }
        if (diff.TotalDays < 7)
        {
            return $"{(int)diff.TotalDays}일 전";
        }

        return timestamp.ToLocalTime().ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    }

    private static string FirstNonEmpty(params string?[] values)
    {
        foreach (string? value in values)
        {
            if (!string.IsNullOrWhiteSpace(value))
            {
                return value.Trim();
            }
        }
        return string.Empty;
    }

    private bool CanCancelShareRequest(DrawingShareParticipant? participant)
    {
        return participant is not null
               && participant.Kind == DrawingShareParticipant.ParticipantKind.Pending
               && participant.CanCancel
               && !string.IsNullOrWhiteSpace(participant.GrantId)
               && !IsLoadingSharedUsers
               && _drawingAccessGrantService.SupportsMutations;
    }

    private async Task CancelShareRequestAsync(DrawingShareParticipant? participant)
    {
        if (!CanCancelShareRequest(participant))
        {
            return;
        }

        if (participant is null)
        {
            return;
        }

        IsLoadingSharedUsers = true;
        SharePanelErrorMessage = string.Empty;
        SharePanelStatusMessage = "공유 요청을 취소하는 중입니다.";
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(10));
            await _drawingAccessGrantService.RevokeGrantAsync(participant.GrantId, cts.Token);
            await RefreshSharedUsersAsync();
            if (IsShareRequestPanelOpen)
            {
                await LoadShareCandidatesAsync(allowWhileSubmitting: true);
            }
            SharePanelStatusMessage = $"{participant.DisplayName}님에 대한 공유 요청을 취소했습니다.";
            Session.Notifications.SetStatus(SharePanelStatusMessage);
        }
        catch (OperationCanceledException)
        {
            SharePanelStatusMessage = string.Empty;
            SharePanelErrorMessage = "공유 요청 취소 시간이 초과되었습니다.";
            Session.Notifications.SetStatus("공유 요청 취소에 실패했습니다.");
        }
        catch (Exception ex)
        {
            SharePanelStatusMessage = string.Empty;
            SharePanelErrorMessage = BuildSharePanelMutationErrorMessage("공유 요청을 취소하지 못했습니다.", ex);
            Session.Notifications.SetStatus("공유 요청 취소에 실패했습니다.");
        }
        finally
        {
            IsLoadingSharedUsers = false;
            RaiseSharePanelStateChanged();
        }
    }

    private void ToggleShareRequestPanel()
    {
        IsShareRequestPanelOpen = !IsShareRequestPanelOpen;
        SharePanelErrorMessage = string.Empty;
        SharePanelStatusMessage = string.Empty;

        if (IsShareRequestPanelOpen)
        {
            _ = LoadShareCandidatesAsync();
        }
    }

    private async Task LoadShareCandidatesAsync(bool allowWhileSubmitting = false)
    {
        if (!CanLoadShareCandidates
            && !(allowWhileSubmitting
                 && _drawingAccessGrantService.SupportsMutations
                 && IsCurrentDrawingOwner
                 && !IsLoadingShareCandidates))
        {
            return;
        }

        ShareCandidates.Clear();
        RaiseShareCandidateSelectionChanged();

        string? departmentId = Session.Auth.DepartmentId;
        if (string.IsNullOrWhiteSpace(departmentId))
        {
            // 부서 정보 부재는 SharePanelErrorMessage 가 아니라 진단 메시지로 노출한다.
            // (Auth.DepartmentId PropertyChanged 가 도착하면 자동으로 다시 시도)
            _lastShareCandidateRawCount = -1;
            Debug.WriteLine("[ResultReview] LoadShareCandidatesAsync skipped: Session.Auth.DepartmentId is empty.");
            RaiseSharePanelStateChanged();
            return;
        }

        string? drawingId = FirstNotEmpty(Session.Workflow.CurrentDrawingItem?.Id, Session.Analysis.AnalysisResult?.DrawingId);
        if (string.IsNullOrWhiteSpace(drawingId))
        {
            SharePanelErrorMessage = "공유 후보를 불러올 도면 ID가 없습니다.";
            return;
        }

        IsLoadingShareCandidates = true;
        SharePanelErrorMessage = string.Empty;
        SharePanelStatusMessage = "공유 후보를 불러오는 중입니다.";
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(10));
            IReadOnlyList<UserDirectoryItem> candidates =
                await _userDirectoryService.GetShareCandidatesAsync(
                    departmentId,
                    Session.Auth.DepartmentName,
                    drawingId,
                    ShareCandidateSearchKeyword,
                    cts.Token);

            // 진단 로그: 백엔드에서 받아온 원본 결과 수와 필터 통과 수를 함께 기록한다.
            int filteredCount = candidates.Count(ShouldShowShareCandidate);
            _lastShareCandidateRawCount = candidates.Count;
            _lastShareCandidateRawRoles = candidates.Select(c => c.Role ?? string.Empty).ToArray();
            Debug.WriteLine(
                $"[ResultReview] ShareCandidates fetched: " +
                $"departmentId='{departmentId}', drawingId='{drawingId}', " +
                $"keyword='{ShareCandidateSearchKeyword}', " +
                $"rawCount={candidates.Count}, afterRoleFilter={filteredCount}, " +
                $"rawRoles=[{string.Join(",", candidates.Select(c => c.Role))}]");

            foreach (ShareCandidateUserViewModel candidate in candidates
                         .Where(ShouldShowShareCandidate)
                         .Select(MapShareCandidate)
                         .OrderBy(item => item.DisplayName, StringComparer.CurrentCultureIgnoreCase))
            {
                ShareCandidates.Add(candidate);
            }

            // 결과는 ShareCandidatesDiagnosticMessage 와 ShareCandidates 컬렉션으로 노출한다.
            // (SharePanelStatusMessage 는 공유 박스 하단 공통 상태 메시지로만 사용)
            SharePanelStatusMessage = string.Empty;

            // 공유 현황(좌측 리스트)에 표시되는 pending grant 의 이름은
            // 처음 RebuildShareParticipants 호출 시점엔 ShareCandidates 가 아직 비어 있어
            // '사용자 정보 없음' 으로 표시될 수 있다. 후보 목록을 채운 직후 다시 빌드해서
            // UserId 역추적 폴백이 정상 동작하도록 한다.
            if (_currentDrawingGrants.Count > 0)
            {
                RebuildShareParticipants(_currentDrawingGrants);
            }
        }
        catch (OperationCanceledException)
        {
            SharePanelStatusMessage = string.Empty;
            SharePanelErrorMessage = "공유 후보 조회 시간이 초과되었습니다.";
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultReview] ShareCandidates load failed: {ex}");
            SharePanelStatusMessage = string.Empty;
            SharePanelErrorMessage = BuildSharePanelLoadErrorMessage(ex);
        }
        finally
        {
            IsLoadingShareCandidates = false;
            RaiseSharePanelStateChanged();
        }
    }

    private async Task SubmitSelectedShareRequestsAsync()
    {
        if (!CanCreateDrawingShare)
        {
            Session.Notifications.SetStatus("현재 도면은 공유 요청을 만들 수 없습니다.");
            return;
        }

        string? drawingId = FirstNotEmpty(Session.Workflow.CurrentDrawingItem?.Id, Session.Analysis.AnalysisResult?.DrawingId);
        if (string.IsNullOrWhiteSpace(drawingId))
        {
            SharePanelErrorMessage = "공유 요청을 만들 도면 ID가 없습니다.";
            return;
        }

        List<ShareCandidateUserViewModel> selected = ShareCandidates
            .Where(item => item.IsSelected && !item.IsDisabled)
            .ToList();

        if (selected.Count == 0)
        {
            SharePanelErrorMessage = "공유 요청을 보낼 직원을 선택해 주세요.";
            return;
        }

        foreach (ShareCandidateUserViewModel candidate in selected)
        {
            if (!Guid.TryParse(candidate.UserId, out _))
            {
                SharePanelErrorMessage = $"{candidate.DisplayName} 사용자의 식별자가 올바르지 않아 공유 요청을 보낼 수 없습니다.";
                return;
            }
        }

        if (!TryParseShareDuration(out int? durationDays, out string? durationError))
        {
            SharePanelErrorMessage = durationError ?? "공유 기간을 확인해 주세요.";
            return;
        }

        IsLoadingSharedUsers = true;
        SharePanelErrorMessage = string.Empty;
        SharePanelStatusMessage = "공유 요청을 보내는 중입니다.";

        List<string> succeeded = new();
        List<(string DisplayName, string Reason)> failedResults = new();
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(Math.Max(10, selected.Count * 10)));
            foreach (ShareCandidateUserViewModel candidate in selected)
            {
                try
                {
                    await _drawingAccessGrantService.CreateGrantAsync(
                        drawingId,
                        candidate.UserId,
                        durationDays,
                        cts.Token);
                    succeeded.Add(candidate.DisplayName);
                }
                catch (Exception ex) when (ex is not OperationCanceledException)
                {
                    failedResults.Add((
                        candidate.DisplayName,
                        BuildSharePanelMutationErrorMessage("\uC2E4\uD328", ex)));
                }
            }

            if (succeeded.Count > 0)
            {
                await RefreshSharedUsersAsync();
                ClearShareCandidateSelection();
                if (IsShareRequestPanelOpen)
                {
                    await LoadShareCandidatesAsync(allowWhileSubmitting: true);
                }
            }

            if (failedResults.Count == 0)
            {
                ShareDurationDaysText = string.Empty;
                SharePanelStatusMessage = $"{succeeded.Count}명에게 공유 요청을 보냈습니다.";
                Session.Notifications.SetStatus(SharePanelStatusMessage);
            }
            else if (succeeded.Count > 0)
            {
                SharePanelStatusMessage = $"{succeeded.Count}명에게 공유 요청을 보냈습니다.";
                SharePanelErrorMessage = $"{failedResults.Count}\uBA85 \uACF5\uC720 \uC694\uCCAD\uC774 \uC2E4\uD328\uD588\uC2B5\uB2C8\uB2E4. {BuildShareRequestFailureSummary(failedResults)}";
                Session.Notifications.SetStatus("\uC77C\uBD80 \uACF5\uC720 \uC694\uCCAD\uC774 \uC2E4\uD328\uD588\uC2B5\uB2C8\uB2E4.");
            }
            else
            {
                SharePanelStatusMessage = string.Empty;
                SharePanelErrorMessage = $"\uACF5\uC720 \uC694\uCCAD\uC774 \uBAA8\uB450 \uC2E4\uD328\uD588\uC2B5\uB2C8\uB2E4. {BuildShareRequestFailureSummary(failedResults)}";
                Session.Notifications.SetStatus("\uACF5\uC720 \uC694\uCCAD\uC774 \uBAA8\uB450 \uC2E4\uD328\uD588\uC2B5\uB2C8\uB2E4.");
            }
        }
        catch (OperationCanceledException)
        {
            SharePanelStatusMessage = string.Empty;
            SharePanelErrorMessage = "공유 요청 처리 시간이 초과되었습니다.";
            Session.Notifications.SetStatus("공유 요청 처리가 실패했습니다.");
        }
        finally
        {
            IsLoadingSharedUsers = false;
            RaiseSharePanelStateChanged();
        }
    }
    private bool CanStartRevokeShare(SharedUserListItem? item)
    {
        return item is not null
            && item.CanRevoke
            && CanRevokeDrawingShare
            && !IsLoadingSharedUsers
            && !IsConfirmingShareRevoke;
    }

    private ShareCandidateUserViewModel MapShareCandidate(UserDirectoryItem item)
    {
        string disabledReason = ResolveShareCandidateDisabledReason(item.UserId);
        bool isPending = IsCandidatePending(item.UserId);
        return new ShareCandidateUserViewModel(
            item.UserId,
            item.Name,
            item.Email,
            item.DepartmentName,
            item.Role,
            disabledReason,
            isPending,
            RaiseShareCandidateSelectionChanged);
    }

    private bool IsCandidatePending(string userId)
    {
        if (string.IsNullOrWhiteSpace(userId))
        {
            return false;
        }

        return _currentDrawingGrants.Any(grant =>
            !string.IsNullOrWhiteSpace(grant.GranteeUserId)
            && string.Equals(grant.GranteeUserId.Trim(), userId.Trim(), StringComparison.OrdinalIgnoreCase)
            && grant.Status?.Trim().StartsWith("PENDING", StringComparison.OrdinalIgnoreCase) == true);
    }

    private bool ShouldShowShareCandidate(UserDirectoryItem item)
    {
        if (string.IsNullOrWhiteSpace(item.UserId))
        {
            return false;
        }

        string? currentUserId = Session.Auth.CurrentUserId;
        if (!string.IsNullOrWhiteSpace(currentUserId)
            && string.Equals(item.UserId.Trim(), currentUserId.Trim(), StringComparison.OrdinalIgnoreCase))
        {
            return false;
        }

        // role 정책 (A): 관리자/팀장 제외, 엔지니어만 공유 후보로 노출.
        // 백엔드 응답 schema 에 role 이 채워 오면(소문자 'admin'/'manager'/'engineer')
        // IsGeneralEmployee 가 ADMIN/MANAGER 를 정확히 걸러 낸다 — 이것이 정상 경로.
        if (!string.IsNullOrWhiteSpace(item.Role))
        {
            return UserRolePolicy.IsGeneralEmployee(item.Role);
        }

        // [임시 폴백] 백엔드가 /api/v1/departments/{id}/members 응답에 role 을 아직 안 보낼 때.
        // 이름이 '팀장' 또는 '부서장' 으로 끝나는 계정은 관리자로 간주해 제외.
        // (실제 사람 이름은 '팀장'/'부서장' 으로 끝나지 않는 한국 조직 관행에 기반)
        // 백엔드가 role 을 정상 송출하기 시작하면 이 폴백은 자동으로 우회되며,
        // IsGeneralEmployee 의 엄격한 ADMIN/MANAGER 제외가 그대로 동작한다.
        // TODO: 백엔드가 role 을 안정적으로 응답에 포함시키면 본 폴백 블록 제거.
        if (LooksLikeTeamLeadName(item.Name))
        {
            return false;
        }

        return true;
    }

    /// <summary>
    /// 임시: 이름이 '팀장'/'부서장' 으로 끝나는 계정을 관리자로 간주하기 위한 휴리스틱.
    /// role 필드가 비어 있는 백엔드 응답에 대한 폴백 분기에서만 사용한다.
    /// </summary>
    private static bool LooksLikeTeamLeadName(string? name)
    {
        if (string.IsNullOrWhiteSpace(name))
        {
            return false;
        }

        string trimmed = name.Trim();
        return trimmed.EndsWith("팀장", StringComparison.Ordinal)
            || trimmed.EndsWith("부서장", StringComparison.Ordinal)
            || trimmed.EndsWith("팀장님", StringComparison.Ordinal)
            || trimmed.EndsWith("부서장님", StringComparison.Ordinal);
    }

    private string ResolveShareCandidateDisabledReason(string userId)
    {
        if (string.IsNullOrWhiteSpace(userId))
        {
            return "사용자 식별자를 확인할 수 없습니다.";
        }

        if (!Guid.TryParse(userId, out _))
        {
            return "사용자 식별자를 확인할 수 없습니다.";
        }

        string? currentUserId = Session.Auth.CurrentUserId;
        if (!string.IsNullOrWhiteSpace(currentUserId)
            && string.Equals(userId.Trim(), currentUserId.Trim(), StringComparison.OrdinalIgnoreCase))
        {
            return "본인에게는 공유 요청을 보낼 수 없습니다.";
        }

        DrawingAccessGrantItem? grant = _currentDrawingGrants.FirstOrDefault(item =>
            string.Equals(item.GranteeUserId, userId.Trim(), StringComparison.OrdinalIgnoreCase)
            && IsBlockingShareGrantStatus(item.Status));

        if (grant is null)
        {
            return string.Empty;
        }

        return string.Equals(grant.Status, "APPROVED", StringComparison.OrdinalIgnoreCase)
            ? "이미 공유된 사용자입니다."
            : "이미 승인 대기 중인 사용자입니다.";
    }

    private static bool IsBlockingShareGrantStatus(string? status)
    {
        string normalized = status?.Trim().ToUpperInvariant() ?? string.Empty;
        return normalized == "APPROVED"
            || normalized.StartsWith("PENDING", StringComparison.OrdinalIgnoreCase);
    }

    private bool TryParseShareDuration(out int? durationDays, out string? errorMessage)
    {
        durationDays = null;
        errorMessage = null;

        if (string.IsNullOrWhiteSpace(ShareDurationDaysText))
        {
            return true;
        }

        if (!int.TryParse(ShareDurationDaysText.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out int parsed)
            || parsed < 1
            || parsed > 36500)
        {
            errorMessage = "공유 기간은 비워두거나 1~36500 사이의 일수로 입력해 주세요.";
            return false;
        }

        durationDays = parsed;
        return true;
    }

    private void ClearShareCandidateSelection()
    {
        foreach (ShareCandidateUserViewModel candidate in ShareCandidates)
        {
            candidate.IsSelected = false;
        }

        RaiseShareCandidateSelectionChanged();
    }

    private void RaiseShareCandidateSelectionChanged()
    {
        OnPropertyChanged(nameof(SelectedShareCandidateCount));
        OnPropertyChanged(nameof(SelectedShareCandidateCountText));
        _createDrawingShareCommand.RaiseCanExecuteChanged();
        _submitSelectedShareRequestsCommand.RaiseCanExecuteChanged();
    }

    private void ShowRevokeShareConfirmation(SharedUserListItem? item)
    {
        if (!CanStartRevokeShare(item))
        {
            Session.Notifications.SetStatus("공유 권한을 회수할 수 없습니다.");
            return;
        }

        _pendingRevokeShareItem = item;
        SharePanelErrorMessage = string.Empty;
        SharePanelStatusMessage = "회수할 공유 권한을 확인해 주세요.";
        RaiseRevokeShareConfirmationStateChanged();
        RaiseSharePanelStateChanged();
    }

    private async Task ConfirmRevokeShareAsync()
    {
        SharedUserListItem? item = _pendingRevokeShareItem;
        ClearRevokeShareConfirmation();
        await RevokeShareAsync(item);
    }

    private void CancelRevokeShareConfirmation()
    {
        ClearRevokeShareConfirmation();
        SharePanelStatusMessage = "공유 권한 회수를 취소했습니다.";
        RaiseSharePanelStateChanged();
    }

    private void ClearRevokeShareConfirmation()
    {
        if (_pendingRevokeShareItem is null)
        {
            RaiseRevokeShareConfirmationStateChanged();
            return;
        }

        _pendingRevokeShareItem = null;
        RaiseRevokeShareConfirmationStateChanged();
    }

    private async Task RevokeShareAsync(SharedUserListItem? item)
    {
        if (item is null || !CanRevokeDrawingShare || !item.CanRevoke)
        {
            SharePanelErrorMessage = "공유 권한을 회수할 수 없습니다.";
            Session.Notifications.SetStatus("공유 권한 회수에 실패했습니다.");
            return;
        }

        if (string.IsNullOrWhiteSpace(item.GrantId))
        {
            SharePanelErrorMessage = "공유 권한 정보가 부족해 회수할 수 없습니다.";
            Session.Notifications.SetStatus("공유 권한 회수에 실패했습니다.");
            return;
        }

        IsLoadingSharedUsers = true;
        SharePanelErrorMessage = string.Empty;
        SharePanelStatusMessage = "공유 권한을 회수하는 중입니다.";
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(10));
            await _drawingAccessGrantService.RevokeGrantAsync(item.GrantId, cts.Token);
            await RefreshSharedUsersAsync();
            SharePanelStatusMessage = $"{item.DisplayUserName}님의 공유 권한을 회수했습니다.";
            Session.Notifications.SetStatus(SharePanelStatusMessage);
        }
        catch (OperationCanceledException)
        {
            SharePanelStatusMessage = string.Empty;
            SharePanelErrorMessage = "공유 권한 회수 요청 시간이 초과되었습니다.";
            Session.Notifications.SetStatus("공유 권한 회수에 실패했습니다.");
        }
        catch (Exception ex)
        {
            SharePanelStatusMessage = string.Empty;
            SharePanelErrorMessage = BuildSharePanelMutationErrorMessage("공유 권한을 회수하지 못했습니다.", ex);
            Session.Notifications.SetStatus("공유 권한 회수에 실패했습니다.");
        }
        finally
        {
            IsLoadingSharedUsers = false;
            RaiseSharePanelStateChanged();
        }
    }

    private void RaiseSharePanelStateChanged()
    {
        OnPropertyChanged(nameof(HasSharedUsers));
        OnPropertyChanged(nameof(HasShareParticipants));
        OnPropertyChanged(nameof(ShareParticipantsCount));
        OnPropertyChanged(nameof(ShareParticipantsCountText));
        OnPropertyChanged(nameof(HasShareCandidates));
        OnPropertyChanged(nameof(HasNoShareCandidates));
        OnPropertyChanged(nameof(ShareCandidatesDiagnosticMessage));
        OnPropertyChanged(nameof(HasShareCandidatesDiagnosticMessage));
        OnPropertyChanged(nameof(SelectedShareCandidateCount));
        OnPropertyChanged(nameof(SelectedShareCandidateCountText));
        OnPropertyChanged(nameof(IsLoadingSharedUsers));
        OnPropertyChanged(nameof(IsLoadingShareCandidates));
        OnPropertyChanged(nameof(IsShareRequestPanelOpen));
        OnPropertyChanged(nameof(ShareRequestPanelButtonText));
        OnPropertyChanged(nameof(SharePanelStatusMessage));
        OnPropertyChanged(nameof(HasSharePanelStatusMessage));
        OnPropertyChanged(nameof(SharePanelErrorMessage));
        OnPropertyChanged(nameof(HasSharePanelErrorMessage));
        OnPropertyChanged(nameof(ShareDurationDaysText));
        OnPropertyChanged(nameof(ShareCandidateSearchKeyword));
        OnPropertyChanged(nameof(IsCurrentDrawingOwner));
        OnPropertyChanged(nameof(CanManageCurrentDrawingShare));
        OnPropertyChanged(nameof(CanCreateDrawingShare));
        OnPropertyChanged(nameof(CanLoadShareCandidates));
        OnPropertyChanged(nameof(CanRevokeDrawingShare));
        OnPropertyChanged(nameof(CanViewDrawingSharePanel));
        _createDrawingShareCommand.RaiseCanExecuteChanged();
        _toggleShareRequestPanelCommand.RaiseCanExecuteChanged();
        _loadShareCandidatesCommand.RaiseCanExecuteChanged();
        _searchShareCandidatesCommand.RaiseCanExecuteChanged();
        _reloadShareCandidatesCommand.RaiseCanExecuteChanged();
        _submitSelectedShareRequestsCommand.RaiseCanExecuteChanged();
        _revokeShareCommand.RaiseCanExecuteChanged();
        _cancelShareRequestCommand.RaiseCanExecuteChanged();
        _confirmRevokeShareCommand.RaiseCanExecuteChanged();
        _cancelRevokeShareCommand.RaiseCanExecuteChanged();
    }

    private void RaiseRevokeShareConfirmationStateChanged()
    {
        OnPropertyChanged(nameof(IsConfirmingShareRevoke));
        OnPropertyChanged(nameof(PendingRevokeShareTitle));
        OnPropertyChanged(nameof(PendingRevokeShareMessage));
        OnPropertyChanged(nameof(PendingRevokeShareSummary));
        OnPropertyChanged(nameof(PendingRevokeSharePrimaryText));
        _revokeShareCommand.RaiseCanExecuteChanged();
        _confirmRevokeShareCommand.RaiseCanExecuteChanged();
        _cancelRevokeShareCommand.RaiseCanExecuteChanged();
    }

    private bool IsCurrentUserOwnerOf(DrawingListItem? drawingItem)
    {
        string? currentUserId = Session.Auth.CurrentUserId;
        if (drawingItem is null
            || string.IsNullOrWhiteSpace(drawingItem.OwnerId)
            || string.IsNullOrWhiteSpace(currentUserId))
        {
            return false;
        }

        return string.Equals(
            drawingItem.OwnerId.Trim(),
            currentUserId.Trim(),
            StringComparison.OrdinalIgnoreCase);
    }

    private static SharedUserListItem MapSharedUserItem(DrawingAccessGrantItem grant)
    {
        string userId = NormalizeText(grant.GranteeUserId) ?? string.Empty;

        return new SharedUserListItem
        {
            GrantId = grant.Id,
            UserId = userId,
            ShortUserId = AbbreviateUuid(userId) ?? string.Empty,
            DisplayName = UserDisplayName.Resolve(
                displayName: grant.GranteeDisplayName,
                name: grant.GranteeName,
                email: grant.GranteeEmail,
                departmentName: grant.GranteeDepartmentName,
                role: grant.GranteeRole),
            UserName = UserDisplayName.Resolve(
                name: grant.GranteeName,
                email: grant.GranteeEmail,
                departmentName: grant.GranteeDepartmentName,
                role: grant.GranteeRole),
            Email = NormalizeText(grant.GranteeEmail) ?? string.Empty,
            DepartmentName = NormalizeText(grant.GranteeDepartmentName) ?? string.Empty,
            AccessScope = grant.Scope,
            SharedUntil = grant.ExpiresAt,
            Status = ResolveGrantStatusLabel(grant.Status),
            CanRevoke = grant.CanRevoke
        };
    }

    private static string? FirstNonUuid(params string?[] values)
    {
        return values
            .Select(NormalizeText)
            .FirstOrDefault(value => !string.IsNullOrWhiteSpace(value) && !IsUuidText(value));
    }

    private static bool IsUuidText(string? value)
    {
        return UserDisplayName.LooksLikeIdentifier(value);
    }

    private static string? AbbreviateUuid(string? value)
    {
        string? normalized = NormalizeText(value);
        if (string.IsNullOrWhiteSpace(normalized) || !Guid.TryParse(normalized, out _))
        {
            return null;
        }

        return normalized.Length <= 12
            ? normalized
            : $"{normalized[..8]}...{normalized[^4..]}";
    }

    private static string ResolveGrantStatusLabel(string? status)
    {
        return status?.Trim().ToUpperInvariant() switch
        {
            "APPROVED" => "공유 중",
            "PENDING_LEAD" => "부서장 승인 대기",
            "PENDING_CHIEF" => "상위 승인 대기",
            "REJECTED" => "거절됨",
            "REVOKED" => "회수됨",
            _ => string.IsNullOrWhiteSpace(status) ? "-" : status.Trim()
        };
    }

    private string? ResolveServerDrawingId(string purpose)
    {
        string? analysisResultDrawingId = Session.Analysis.AnalysisResult?.DrawingId;
        string? currentDrawingItemId = Session.Workflow.CurrentDrawingItem?.Id;
        string? saveReferenceDrawingId = ExtractDrawingIdFromStorageReference(Session.Save.SaveResult?.StorageReference);

        string? drawingId = FirstValidServerDrawingId(
            analysisResultDrawingId,
            currentDrawingItemId,
            saveReferenceDrawingId);

        RenderDiagnosticsLogger.LogDrawingIdTrace(
            nameof(ResultReviewViewModel),
            $"{purpose}-resolve",
            ("AnalysisResult.DrawingId", analysisResultDrawingId),
            ("CurrentDrawingItem.Id", currentDrawingItemId),
            ("SaveResult.StorageReference.drawingId", saveReferenceDrawingId),
            ("resolvedDrawingId", drawingId));

        return drawingId;
    }

    private static string? FirstValidServerDrawingId(params string?[] values)
    {
        foreach (string? value in values)
        {
            if (IsUsableServerDrawingId(value))
            {
                return value!.Trim();
            }
        }

        return null;
    }

    private static bool IsUsableServerDrawingId(string? value)
    {
        return !string.IsNullOrWhiteSpace(value)
            && !value.Trim().StartsWith("local-", StringComparison.OrdinalIgnoreCase)
            && Guid.TryParse(value.Trim(), out _);
    }

    private static string? ExtractDrawingIdFromStorageReference(string? value)
    {
        const string Prefix = "drawing:";
        if (string.IsNullOrWhiteSpace(value)
            || !value.Trim().StartsWith(Prefix, StringComparison.OrdinalIgnoreCase))
        {
            return null;
        }

        return value.Trim()[Prefix.Length..];
    }

    private static string FormatJsonForDisplay(string rawJson)
    {
        if (string.IsNullOrWhiteSpace(rawJson))
        {
            return string.Empty;
        }

        try
        {
            using JsonDocument document = JsonDocument.Parse(rawJson);
            return JsonSerializer.Serialize(
                document.RootElement,
                new JsonSerializerOptions { WriteIndented = true });
        }
        catch (JsonException)
        {
            return rawJson.Trim();
        }
    }

    private static string BuildRawResultJsonErrorMessage(Exception exception)
    {
        ApiException? apiException = exception as ApiException
            ?? exception.InnerException as ApiException;

        if (apiException is not null)
        {
            return apiException.StatusCode switch
            {
                HttpStatusCode.Unauthorized => "원본 JSON을 확인하려면 다시 로그인해 주세요.",
                HttpStatusCode.Forbidden => "이 도면의 원본 JSON을 확인할 권한이 없습니다.",
                HttpStatusCode.NotFound => "원본 JSON을 불러올 수 없습니다. 분석 결과가 아직 준비되지 않았습니다.",
                HttpStatusCode.Conflict => "분석 결과가 아직 준비되지 않았습니다.",
                (HttpStatusCode)422 => "원본 JSON을 불러올 수 없습니다. 도면 식별자를 확인해 주세요.",
                _ when (int)apiException.StatusCode >= 500 => "서버 오류로 원본 JSON을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.",
                _ => "원본 JSON을 불러오지 못했습니다. 서버 응답을 확인해 주세요."
            };
        }

        if (exception is OperationCanceledException)
        {
            return "원본 JSON 조회가 취소되었습니다.";
        }

        return "원본 JSON을 불러오지 못했습니다.";
    }

    private static string BuildSharePanelLoadErrorMessage(Exception exception)
    {
        if (exception is ApiException apiException && apiException.StatusCode == HttpStatusCode.Forbidden)
        {
            return "이 도면의 공유 목록은 도면 소유자 또는 관리자만 조회할 수 있습니다.";
        }

        return $"공유 목록을 불러오지 못했습니다. {exception.Message}";
    }

    private static string BuildShareRequestFailureSummary(IReadOnlyList<(string DisplayName, string Reason)> failedResults)
    {
        string summary = string.Join(
            " / ",
            failedResults
                .Take(3)
                .Select(item => $"{item.DisplayName}: {item.Reason}"));

        return failedResults.Count > 3
            ? $"{summary} / \uC678 {failedResults.Count - 3}\uBA85"
            : summary;
    }

    private static string BuildSharePanelMutationErrorMessage(string prefix, Exception exception)
    {
        if (exception is ApiException grantPolicyException
            && ContainsGrantPolicyError(grantPolicyException.ResponseBody))
        {
            return ApiErrorMessageMapper.ToGrantPolicyMessage(prefix, grantPolicyException);
        }

        if (exception is ApiException apiException)
        {
            return apiException.StatusCode switch
            {
                HttpStatusCode.Forbidden => $"{prefix} 이 도면의 공유 권한이 없습니다.",
                HttpStatusCode.NotFound => $"{prefix} 도면 또는 공유 요청을 찾을 수 없습니다.",
                (HttpStatusCode)409 => $"{prefix} 이미 활성화된 공유 요청이 있을 수 있습니다.",
                (HttpStatusCode)422 => $"{prefix} 사용자 ID 또는 공유 기간을 확인해 주세요.",
                _ => $"{prefix} 서버 응답을 확인해 주세요. ({(int)apiException.StatusCode})"
            };
        }

        return $"{prefix} {exception.Message}";
    }

    private static bool ContainsGrantPolicyError(string responseBody)
    {
        return !string.IsNullOrWhiteSpace(responseBody)
               && (responseBody.Contains("VALIDATION_ERROR", StringComparison.OrdinalIgnoreCase)
                   || responseBody.Contains("GRANT_EXPIRES_TOO_SOON", StringComparison.OrdinalIgnoreCase)
                   || responseBody.Contains("GRANT_DURATION_EXCEEDED", StringComparison.OrdinalIgnoreCase)
                   || responseBody.Contains("GRANT_PERMANENT_DISALLOWED", StringComparison.OrdinalIgnoreCase));
    }

    private void RaiseResultCollectionStateChanged()
    {
        OnPropertyChanged(nameof(HasRecognizedObjects));
        OnPropertyChanged(nameof(HasRecognizedConnections));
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

    private static string NormalizeExportExtension(string extension)
    {
        string normalized = string.IsNullOrWhiteSpace(extension) ? ".png" : extension.Trim();
        return normalized.StartsWith(".", StringComparison.Ordinal) ? normalized : "." + normalized;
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
        OnPropertyChanged(nameof(ShouldShowResultReviewStatusCard));
        OnPropertyChanged(nameof(ResultReviewStatusTitle));
        OnPropertyChanged(nameof(ResultReviewStatusMessage));
        OnPropertyChanged(nameof(EmptyResultMessage));
        OnPropertyChanged(nameof(PartialResultMessage));
        OnPropertyChanged(nameof(ParseFailureMessage));
        OnPropertyChanged(nameof(NoSceneMessage));
        OnPropertyChanged(nameof(EndpointResolutionMessage));
        OnPropertyChanged(nameof(DiagramEmptyStateTitle));
        OnPropertyChanged(nameof(DiagramEmptyStateDescription));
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

    public sealed class DiagramBackgroundModeOption
    {
        public DiagramBackgroundModeOption(DiagramBackgroundMode mode, string displayName)
        {
            Mode = mode;
            DisplayName = displayName;
        }

        public DiagramBackgroundMode Mode { get; }

        public string DisplayName { get; }
    }

    public sealed class ShareCandidateUserViewModel : ObservableObject
    {
        private readonly Action _selectionChanged;
        private bool _isSelected;

        public ShareCandidateUserViewModel(
            string userId,
            string name,
            string email,
            string departmentName,
            string role,
            string disabledReason,
            bool isPending,
            Action selectionChanged)
        {
            UserId = userId ?? string.Empty;
            Name = name ?? string.Empty;
            Email = email ?? string.Empty;
            DepartmentName = departmentName ?? string.Empty;
            Role = role ?? string.Empty;
            DisabledReason = disabledReason ?? string.Empty;
            IsPending = isPending;
            _selectionChanged = selectionChanged ?? throw new ArgumentNullException(nameof(selectionChanged));
        }

        /// <summary>이 후보가 이미 본 도면에 대해 승인 대기 중인 상태인지 여부.</summary>
        public bool IsPending { get; }

        /// <summary>대기 상태 뱃지 라벨(대기). 비어 있으면 미표시.</summary>
        public string PendingBadgeText => IsPending ? "대기" : string.Empty;

        /// <summary>아바타에 표시할 한 글자.</summary>
        public string AvatarText
        {
            get
            {
                string source = DisplayName;
                if (string.IsNullOrEmpty(source))
                {
                    return "?";
                }
                return source.Substring(0, 1).ToUpper(CultureInfo.CurrentCulture);
            }
        }

        public string UserId { get; }

        public string Name { get; }

        public string Email { get; }

        public string DepartmentName { get; }

        public string Role { get; }

        public bool IsSelected
        {
            get => _isSelected;
            set
            {
                bool nextValue = value && !IsDisabled;
                if (SetProperty(ref _isSelected, nextValue))
                {
                    _selectionChanged();
                }
            }
        }

        public bool IsDisabled => !string.IsNullOrWhiteSpace(DisabledReason);

        public string DisabledReason { get; }

        public string DisplayName => UserDisplayName.Resolve(
            name: Name,
            email: Email,
            departmentName: DepartmentName,
            role: Role);

        public string DisplayText
        {
            get
            {
                string email = string.IsNullOrWhiteSpace(Email) ? "이메일 정보 없음" : Email;
                string department = string.IsNullOrWhiteSpace(DepartmentName) ? "부서 정보 없음" : DepartmentName;
                return $"{DisplayName} · {email} · {department}";
            }
        }

        public bool HasDisabledReason => IsDisabled;
    }

    public sealed class SharedUserListItem
    {
        public string GrantId { get; init; } = string.Empty;

        public string UserId { get; init; } = string.Empty;

        public string ShortUserId { get; init; } = string.Empty;

        public string DisplayName { get; init; } = string.Empty;

        public string UserName { get; init; } = string.Empty;

        public string Email { get; init; } = string.Empty;

        public string DepartmentName { get; init; } = string.Empty;

        public string AccessScope { get; init; } = string.Empty;

        public DateTime? SharedUntil { get; init; }

        public string Status { get; init; } = string.Empty;

        public bool CanRevoke { get; init; }

        public string DisplayUserName
        {
            get
            {
                string? displayName = ResultReviewViewModel.FirstNonUuid(DisplayName);
                if (!string.IsNullOrWhiteSpace(displayName))
                {
                    return displayName;
                }

                string? userName = ResultReviewViewModel.FirstNonUuid(UserName);
                if (!string.IsNullOrWhiteSpace(userName))
                {
                    return userName;
                }

                return UserDisplayName.Resolve(
                    email: Email,
                    departmentName: DepartmentName);
            }
        }

        public string DisplayMeta
        {
            get
            {
                string department = string.IsNullOrWhiteSpace(DepartmentName) ? "부서 정보 없음" : DepartmentName;
                string scope = string.IsNullOrWhiteSpace(AccessScope) ? "공유 범위 미지정" : AccessScope;
                string sharedUntil = SharedUntil.HasValue
                    ? SharedUntil.Value.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)
                    : "만료일 없음";

                return $"{department} · {scope} · {sharedUntil}";
            }
        }

        public string DisplayStatus => string.IsNullOrWhiteSpace(Status) ? "-" : Status;
    }

    /// <summary>
    /// 도면 공유 박스 '공유 현황' 통합 리스트의 한 행을 표현하는 모델.
    /// 소유자(Owner), 승인된 공유 사용자(Approved), 승인 대기 중인 요청(Pending) 세 종류를 하나의 컬렉션으로 보여준다.
    /// </summary>
    public sealed class DrawingShareParticipant
    {
        public enum ParticipantKind
        {
            Owner,
            Approved,
            Pending
        }

        public ParticipantKind Kind { get; init; }

        public string GrantId { get; init; } = string.Empty;

        public string UserId { get; init; } = string.Empty;

        public string DisplayName { get; init; } = string.Empty;

        public string DepartmentName { get; init; } = string.Empty;

        /// <summary>현재 로그인된 사용자 본인이면 true (이름 옆에 ' · 나' 표기에 활용).</summary>
        public bool IsCurrentUser { get; init; }

        /// <summary>아바타 원 안에 표시할 한 글자(보통 성씨).</summary>
        public string AvatarText { get; init; } = "?";

        /// <summary>부서명 뒤에 이어 붙일 보조 문구 (예: '2일 전', '김지훈 요청 · 방금 · 부서장 승인 대기').</summary>
        public string SubtitleSuffix { get; init; } = string.Empty;

        /// <summary>요청 취소 가능 여부 (Pending 상태에서 소유자 또는 요청자 본인일 때).</summary>
        public bool CanCancel { get; init; }

        public bool IsOwner => Kind == ParticipantKind.Owner;

        public bool IsApproved => Kind == ParticipantKind.Approved;

        public bool IsPending => Kind == ParticipantKind.Pending;

        public bool HasBadge => IsOwner || IsPending;

        public string BadgeText => Kind switch
        {
            ParticipantKind.Owner => "소유자",
            ParticipantKind.Pending => "승인 대기",
            _ => string.Empty
        };

        /// <summary>이름 표시 ('나' 표기 포함).</summary>
        public string PrimaryNameDisplay => IsCurrentUser
            ? $"{DisplayName} · 나"
            : DisplayName;

        /// <summary>부서/시점 등을 조합한 부제 (예: '설계1팀 · 2일 전').</summary>
        public string SubtitleDisplay
        {
            get
            {
                string department = string.IsNullOrWhiteSpace(DepartmentName) ? "부서 정보 없음" : DepartmentName;
                return string.IsNullOrWhiteSpace(SubtitleSuffix)
                    ? department
                    : $"{department} · {SubtitleSuffix}";
            }
        }
    }
}
