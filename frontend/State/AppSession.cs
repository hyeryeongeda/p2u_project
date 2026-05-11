using System.Collections.ObjectModel;
using System.ComponentModel;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;

namespace frontend.State;

/// <summary>
/// 앱 전역 세션 상태의 facade.
///
/// 내부 구조
///   • 다섯 개의 도메인 슬라이스(<see cref="Auth"/>, <see cref="Workflow"/>, <see cref="Analysis"/>,
///     <see cref="Save"/>, <see cref="Notifications"/>) 가 실제 상태와 mutation 로직을 소유한다.
///   • 본 facade 는 슬라이스의 PropertyChanged 를 자신의 PropertyChanged 로 fan-out 해서
///     기존 <c>Session.PropertyChanged</c> 구독 코드가 마이그레이션 도중에도 그대로 동작하도록 한다.
///   • 다중 슬라이스를 동시에 건드리는 atomic 전이(예: <see cref="BeginNewWorkflow"/>) 는 본 facade 에 둔다.
///
/// 점진적 마이그레이션
///   • 1단계(현재): 기존 호출처와의 호환을 위해 옛 public 프로퍼티/메서드를 슬라이스로 delegating 한다.
///     슬라이스의 setter 는 잠시 public 으로 유지되어, 옛 라인 단위 mutation 도 그대로 컴파일된다.
///   • 2단계: 호출처를 하나씩 슬라이스 action(예: <c>Session.Analysis.BeginAnalysis()</c>) 로 옮긴다.
///   • 3단계: 모든 호출처가 옮겨진 뒤 본 facade 의 옛 properties 를 제거하고, 슬라이스 setter 를 private 으로 닫는다.
/// </summary>
public class AppSession : ObservableObject
{
    public AuthState Auth { get; }
    public WorkflowState Workflow { get; }
    public AnalysisState Analysis { get; }
    public SaveState Save { get; }
    public NotificationState Notifications { get; }

    public AppSession()
    {
        Auth = new AuthState();
        Workflow = new WorkflowState();
        Analysis = new AnalysisState();
        Save = new SaveState();
        Notifications = new NotificationState();

        // 슬라이스의 PropertyChanged 를 facade 의 PropertyChanged 로 fan-out.
        // 기존 코드는 Session.PropertyChanged 한 군데서 모든 상태 변경을 받았는데,
        // 본 fan-out 으로 그 동작이 마이그레이션 도중에도 유지된다.
        // 옛 코드는 e.PropertyName == "IsAnalyzing" 같은 단순 이름 비교를 하므로 슬라이스 prefix 없이 그대로 전파한다.
        Auth.PropertyChanged += RelaySliceChange;
        Workflow.PropertyChanged += RelaySliceChange;
        Analysis.PropertyChanged += RelaySliceChange;
        Save.PropertyChanged += RelaySliceChange;
        Notifications.PropertyChanged += RelaySliceChange;
    }

    private void RelaySliceChange(object? sender, PropertyChangedEventArgs e)
    {
        // 슬라이스 안의 프로퍼티 이름을 그대로 facade 의 변경 이벤트로 다시 발행한다.
        // 옛 구독자들이 nameof(AppSession.IsAnalyzing) 등으로 비교하더라도 일관되게 동작한다.
        OnPropertyChanged(e.PropertyName);
    }

    // =========================================================
    //  옛 facade 호환 properties (1단계: delegating only)
    //  새 코드는 슬라이스 멤버(Auth/Workflow/Analysis/Save/Notifications) 를 직접 사용한다.
    // =========================================================

    // ---- Workflow ----
    public DrawingFile? SelectedDrawingFile
    {
        get => Workflow.SelectedDrawingFile;
        set => Workflow.SelectedDrawingFile = value;
    }

    public WorkflowStep CurrentStep
    {
        get => Workflow.CurrentStep;
        set => Workflow.CurrentStep = value;
    }

    public string CurrentStepLabel => Workflow.CurrentStepLabel;

    public DrawingListItem? CurrentDrawingItem
    {
        get => Workflow.CurrentDrawingItem;
        set => Workflow.CurrentDrawingItem = value;
    }

    public string SelectedFileSummary => Workflow.SelectedFileSummary;

    // ---- Notifications ----
    public string StatusMessage
    {
        get => Notifications.StatusMessage;
        set => Notifications.StatusMessage = value;
    }

    public string ErrorMessage
    {
        get => Notifications.ErrorMessage;
        set => Notifications.ErrorMessage = value;
    }

    public string ConfirmationMessage
    {
        get => Notifications.ConfirmationMessage;
        set => Notifications.ConfirmationMessage = value;
    }

    public CompletionToastInfo? PendingCompletionToast
    {
        get => Notifications.PendingCompletionToast;
        set => Notifications.PendingCompletionToast = value;
    }

    // ---- Analysis ----
    public bool IsAnalyzing
    {
        get => Analysis.IsAnalyzing;
        set => Analysis.IsAnalyzing = value;
    }

    public int AnalysisProgress
    {
        get => Analysis.AnalysisProgress;
        set => Analysis.AnalysisProgress = value;
    }

    public bool IsAnalysisProgressIndeterminate
    {
        get => Analysis.IsAnalysisProgressIndeterminate;
        set => Analysis.IsAnalysisProgressIndeterminate = value;
    }

    public AnalysisProgressStage AnalysisStage
    {
        get => Analysis.AnalysisStage;
        set => Analysis.AnalysisStage = value;
    }

    public AnalysisResult? AnalysisResult
    {
        get => Analysis.AnalysisResult;
        set => Analysis.AnalysisResult = value;
    }

    public ObservableCollection<DrawingListItem> PendingDrawings => Analysis.PendingDrawings;

    public bool SimulateNextAnalysisFailure
    {
        get => Analysis.SimulateNextAnalysisFailure;
        set => Analysis.SimulateNextAnalysisFailure = value;
    }

    // ---- Save ----
    public bool IsSaving
    {
        get => Save.IsSaving;
        set => Save.IsSaving = value;
    }

    public SaveResult? SaveResult
    {
        get => Save.SaveResult;
        set => Save.SaveResult = value;
    }

    public bool HasUnsavedChanges
    {
        get => Save.HasUnsavedChanges;
        set => Save.HasUnsavedChanges = value;
    }

    public bool SimulateNextSaveFailure
    {
        get => Save.SimulateNextSaveFailure;
        set => Save.SimulateNextSaveFailure = value;
    }

    // ---- Auth ----
    public string? CurrentUserIdentifier
    {
        get => Auth.CurrentUserIdentifier;
        set => Auth.CurrentUserIdentifier = value;
    }

    public string? CurrentUserId
    {
        get => Auth.CurrentUserId;
        set => Auth.CurrentUserId = value;
    }

    public string? CurrentUserRole
    {
        get => Auth.CurrentUserRole;
        set => Auth.CurrentUserRole = value;
    }

    public string? CurrentUserName
    {
        get => Auth.CurrentUserName;
        set => Auth.CurrentUserName = value;
    }

    public UserPermissions Permissions => Auth.Permissions;

    public SignUpCompletionInfo? PendingSignUpInfo
    {
        get => Auth.PendingSignUpInfo;
        set => Auth.PendingSignUpInfo = value;
    }

    public bool IsAuthenticated => Auth.IsAuthenticated;

    // =========================================================
    //  다중 슬라이스 atomic 전이 (facade 책임)
    //  여러 슬라이스를 함께 건드려야 하는 흐름은 본 facade 에 모아 둔다.
    // =========================================================

    public void BeginNewWorkflow()
    {
        Workflow.ClearDrawingItem();
        Workflow.ClearFile();
        Analysis.Reset();
        Save.Reset();
        Workflow.NavigateTo(WorkflowStep.Upload);
        Notifications.SetStatus("도면 파일을 업로드해 주세요.");
        Notifications.ClearTransient();
    }

    public void PrepareForDrawing(DrawingFile drawingFile)
    {
        Workflow.ClearDrawingItem();
        Workflow.SelectFile(drawingFile);
        Analysis.Reset();
        Save.Reset();
        Workflow.NavigateTo(WorkflowStep.Upload);
        Notifications.SetStatus($"{drawingFile.FileName} 업로드 준비가 완료되었습니다.");
        Notifications.ClearTransient();
    }

    public void ClearDrawingSelection()
    {
        Workflow.ClearDrawingItem();
        Workflow.ClearFile();
        Analysis.Reset();
        Save.Reset();
        Workflow.NavigateTo(WorkflowStep.Upload);
        Notifications.SetStatus("선택된 파일을 제거했습니다.");
        Notifications.ClearTransient();
    }

    /// <summary>새 분석/저장을 시작하기 직전 결과 상태만 초기화(워크플로우 단계는 건드리지 않는다).</summary>
    public void ResetResults()
    {
        Analysis.Reset();
        Save.Reset();
    }
}
