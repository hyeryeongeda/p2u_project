using System.Collections.ObjectModel;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;

namespace frontend.State;

public class AppSession : ObservableObject
{
    private DrawingFile? _selectedDrawingFile;
    private WorkflowStep _currentStep = WorkflowStep.Home;
    private string _statusMessage = "작업을 시작할 준비가 되었습니다.";
    private string _errorMessage = string.Empty;
    private string _confirmationMessage = string.Empty;
    private bool _isAnalyzing;
    private bool _isSaving;
    private int _analysisProgress;
    private bool _isAnalysisProgressIndeterminate;
    private AnalysisProgressStage _analysisStage = AnalysisProgressStage.Preparing;
    private AnalysisResult? _analysisResult;
    private SaveResult? _saveResult;
    private bool _hasUnsavedChanges;
    private bool _simulateNextAnalysisFailure;
    private bool _simulateNextSaveFailure;
    private bool _autoOpenResultWhenReady = true;
    private string? _currentUserIdentifier;
    private string? _currentUserId;
    private string? _currentUserRole;
    private string? _currentUserName;
    private UserPermissions _permissions = UserPermissions.None;
    private DrawingListItem? _currentDrawingItem;
    private SignUpCompletionInfo? _pendingSignUpInfo;
    private CompletionToastInfo? _pendingCompletionToast;

    public DrawingFile? SelectedDrawingFile
    {
        get => _selectedDrawingFile;
        set
        {
            if (SetProperty(ref _selectedDrawingFile, value))
            {
                OnPropertyChanged(nameof(SelectedFileSummary));
            }
        }
    }

    public WorkflowStep CurrentStep
    {
        get => _currentStep;
        set
        {
            if (SetProperty(ref _currentStep, value))
            {
                OnPropertyChanged(nameof(CurrentStepLabel));
            }
        }
    }

    public string CurrentStepLabel => CurrentStep switch
    {
        WorkflowStep.Home => "대시보드",
        WorkflowStep.Upload => "새 도면",
        WorkflowStep.AnalysisProgress => "처리 중",
        WorkflowStep.ResultReview => "생성된 UI",
        WorkflowStep.SaveResult => "저장",
        _ => "알 수 없음"
    };

    public string StatusMessage
    {
        get => _statusMessage;
        set => SetProperty(ref _statusMessage, value);
    }

    public string ErrorMessage
    {
        get => _errorMessage;
        set => SetProperty(ref _errorMessage, value);
    }

    public string ConfirmationMessage
    {
        get => _confirmationMessage;
        set => SetProperty(ref _confirmationMessage, value);
    }

    public bool IsAnalyzing
    {
        get => _isAnalyzing;
        set => SetProperty(ref _isAnalyzing, value);
    }

    public bool IsSaving
    {
        get => _isSaving;
        set => SetProperty(ref _isSaving, value);
    }

    public int AnalysisProgress
    {
        get => _analysisProgress;
        set => SetProperty(ref _analysisProgress, value);
    }

    public bool IsAnalysisProgressIndeterminate
    {
        get => _isAnalysisProgressIndeterminate;
        set => SetProperty(ref _isAnalysisProgressIndeterminate, value);
    }

    public AnalysisProgressStage AnalysisStage
    {
        get => _analysisStage;
        set => SetProperty(ref _analysisStage, value);
    }

    public AnalysisResult? AnalysisResult
    {
        get => _analysisResult;
        set => SetProperty(ref _analysisResult, value);
    }

    public SaveResult? SaveResult
    {
        get => _saveResult;
        set => SetProperty(ref _saveResult, value);
    }

    public bool HasUnsavedChanges
    {
        get => _hasUnsavedChanges;
        set => SetProperty(ref _hasUnsavedChanges, value);
    }

    public bool SimulateNextAnalysisFailure
    {
        get => _simulateNextAnalysisFailure;
        set => SetProperty(ref _simulateNextAnalysisFailure, value);
    }

    public bool SimulateNextSaveFailure
    {
        get => _simulateNextSaveFailure;
        set => SetProperty(ref _simulateNextSaveFailure, value);
    }

    public bool AutoOpenResultWhenReady
    {
        get => _autoOpenResultWhenReady;
        set => SetProperty(ref _autoOpenResultWhenReady, value);
    }

    public string? CurrentUserIdentifier
    {
        get => _currentUserIdentifier;
        set
        {
            if (SetProperty(ref _currentUserIdentifier, value))
            {
                OnPropertyChanged(nameof(IsAuthenticated));
            }
        }
    }

    public string? CurrentUserId
    {
        get => _currentUserId;
        set => SetProperty(ref _currentUserId, value);
    }

    public string? CurrentUserRole
    {
        get => _currentUserRole;
        set
        {
            if (SetProperty(ref _currentUserRole, value))
            {
                // role 변경 시 capability 매트릭스(UserPermissions) 가 자동으로 새 인스턴스로 갱신된다.
                Permissions = UserPermissions.FromRole(value);
            }
        }
    }

    /// <summary>
    /// 현재 사용자의 권한 집합. <see cref="CurrentUserRole"/> 가 바뀔 때마다 새 인스턴스로 갱신되며,
    /// UI/라우팅 코드는 role 문자열 대신 본 객체의 capability 플래그를 본다.
    /// </summary>
    public UserPermissions Permissions
    {
        get => _permissions;
        private set => SetProperty(ref _permissions, value);
    }

    public string? CurrentUserName
    {
        get => _currentUserName;
        set => SetProperty(ref _currentUserName, value);
    }

    public DrawingListItem? CurrentDrawingItem
    {
        get => _currentDrawingItem;
        set => SetProperty(ref _currentDrawingItem, value);
    }

    /// <summary>
    /// 업로드 직후 ~ 분석 중인 "로컬" 도면들. 백엔드 도면 목록에 아직 반영되기 전에도
    /// 대시보드에 즉시 "생성 중" 행으로 노출되도록 별도로 추적한다.
    /// HomeViewModel 이 CollectionChanged 를 구독해 실시간 반영한다.
    /// </summary>
    public ObservableCollection<DrawingListItem> PendingDrawings { get; } = new();

    /// <summary>
    /// 회원가입 신청 직후 "계정 생성 신청 완료" 화면이 표시할 정보.
    /// SignUpViewModel 이 가입 성공 시 세팅하고, SignUpCompleteViewModel 이 진입 시 1회 읽고 비운다.
    /// 미세팅 상태로 완료 화면이 진입할 경우 화면이 안전한 fallback 표시를 한다.
    /// </summary>
    public SignUpCompletionInfo? PendingSignUpInfo
    {
        get => _pendingSignUpInfo;
        set => SetProperty(ref _pendingSignUpInfo, value);
    }

    /// <summary>
    /// 백그라운드 분석이 완료된 직후 HomeView 가 띄워야 할 토스트 정보.
    /// AnalysisRunner 가 작업 완료 시점에 세팅하고, HomeViewModel 이 활성화될 때 1회 소비한 뒤 null 로 비운다.
    /// 사용자가 다른 화면에 있는 동안 분석이 끝나도, 추후 대시보드로 진입했을 때 토스트가 한 번 표시된다.
    /// </summary>
    public CompletionToastInfo? PendingCompletionToast
    {
        get => _pendingCompletionToast;
        set => SetProperty(ref _pendingCompletionToast, value);
    }

    /// <summary>
    /// 사용자가 로그인된 상태인지 여부. CurrentUserIdentifier 가 비어있지 않으면 true.
    /// </summary>
    public bool IsAuthenticated => !string.IsNullOrWhiteSpace(_currentUserIdentifier);

    public string SelectedFileSummary =>
        SelectedDrawingFile is null
            ? "선택된 도면이 없습니다."
            : $"{SelectedDrawingFile.FileName} ({SelectedDrawingFile.DisplaySize})";

    public void BeginNewWorkflow()
    {
        CurrentDrawingItem = null;
        SelectedDrawingFile = null;
        ResetResults();
        CurrentStep = WorkflowStep.Upload;
        StatusMessage = "도면 파일을 업로드해 주세요.";
        ErrorMessage = string.Empty;
        ConfirmationMessage = string.Empty;
        AutoOpenResultWhenReady = true;
    }

    public void PrepareForDrawing(DrawingFile drawingFile)
    {
        CurrentDrawingItem = null;
        SelectedDrawingFile = drawingFile;
        ResetResults();
        CurrentStep = WorkflowStep.Upload;
        StatusMessage = $"{drawingFile.FileName} 업로드 준비가 완료되었습니다.";
        ErrorMessage = string.Empty;
        ConfirmationMessage = string.Empty;
        AutoOpenResultWhenReady = true;
    }

    public void ClearDrawingSelection()
    {
        CurrentDrawingItem = null;
        SelectedDrawingFile = null;
        ResetResults();
        CurrentStep = WorkflowStep.Upload;
        StatusMessage = "선택된 파일을 제거했습니다.";
        ErrorMessage = string.Empty;
        ConfirmationMessage = string.Empty;
        AutoOpenResultWhenReady = true;
    }

    public void ResetResults()
    {
        IsAnalyzing = false;
        IsSaving = false;
        AnalysisProgress = 0;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Preparing;
        AnalysisResult = null;
        SaveResult = null;
        HasUnsavedChanges = false;
    }
}
