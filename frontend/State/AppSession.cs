using frontend.Core;
using frontend.Models;

namespace frontend.State;

public class AppSession : ObservableObject
{
    private DrawingFile? _selectedDrawingFile;
    private WorkflowStep _currentStep = WorkflowStep.Home;
    private string _statusMessage = "새 작업을 시작할 준비가 되었습니다.";
    private string _errorMessage = string.Empty;
    private string _confirmationMessage = string.Empty;
    private bool _isAnalyzing;
    private bool _isSaving;
    private int _analysisProgress;
    private AnalysisResult? _analysisResult;
    private SaveResult? _saveResult;
    private bool _hasUnsavedChanges;
    private bool _simulateNextAnalysisFailure;
    private bool _simulateNextSaveFailure;
    private bool _autoOpenResultWhenReady = true;
    private string? _currentUserIdentifier;
    private string? _currentUserRole;
    private string? _currentUserName;
    private DrawingListItem? _currentDrawingItem;
    private SignUpCompletionInfo? _pendingSignUpInfo;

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

    /// <summary>
    /// 현재 로그인한 사용자 식별자(이메일 또는 사번).
    /// 로그인 성공 시 LoginViewModel 에서 설정하며, 로그아웃/세션 정리 시 null 로 돌린다.
    /// </summary>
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

    /// <summary>
    /// 현재 로그인한 사용자의 역할(예: "USER", "ADMIN"). 권한 기반 화면 노출에 사용.
    /// </summary>
    public string? CurrentUserRole
    {
        get => _currentUserRole;
        set => SetProperty(ref _currentUserRole, value);
    }

    /// <summary>
    /// 현재 로그인한 사용자의 표시 이름(회원가입 시 입력한 '성함').
    /// 로그인 성공 후 /users/me 응답으로 채워지며, 없으면 호출 측이 이메일 로컬파트로 fallback 한다.
    /// </summary>
    public string? CurrentUserName
    {
        get => _currentUserName;
        set => SetProperty(ref _currentUserName, value);
    }

    /// <summary>
    /// 대시보드에서 진입한 도면의 메타데이터(제목, 등록일/수정일 등).
    /// 도면 상세 화면이 표시할 정보의 출처. 새 도면 업로드 플로우에서는 null.
    /// </summary>
    public DrawingListItem? CurrentDrawingItem
    {
        get => _currentDrawingItem;
        set => SetProperty(ref _currentDrawingItem, value);
    }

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
        AnalysisResult = null;
        SaveResult = null;
        HasUnsavedChanges = false;
    }
}
