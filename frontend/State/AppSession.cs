using System.ComponentModel;
using frontend.Core;
using frontend.Models;

namespace frontend.State;

/// <summary>
/// 앱 전역 세션 상태의 컨테이너.
///
/// 내부 구조
///   • 다섯 개의 도메인 슬라이스(<see cref="Auth"/>, <see cref="Workflow"/>, <see cref="Analysis"/>,
///     <see cref="Save"/>, <see cref="Notifications"/>) 가 실제 상태와 mutation 로직을 소유한다.
///   • 각 슬라이스의 필드는 외부에서 직접 set 할 수 없도록 private setter 로 닫혀 있고,
///     상태 변경은 슬라이스가 노출하는 action 메서드(예: <c>Session.Analysis.BeginAnalysis()</c>) 로만 일어난다.
///   • 본 객체는 슬라이스의 PropertyChanged 를 자신의 PropertyChanged 로 fan-out 해서
///     단일 구독자가 여러 슬라이스의 변경을 한 번에 받을 수 있도록 한다.
///   • 여러 슬라이스를 동시에 건드려야 하는 atomic 전이(예: <see cref="BeginNewWorkflow"/>) 는 본 클래스에 둔다.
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
        // 옛 구독자들이 nameof(AnalysisState.IsAnalyzing) 등으로 비교하더라도 같은 문자열이 도달한다.
        OnPropertyChanged(e.PropertyName);
    }

    // =========================================================
    //  다중 슬라이스 atomic 전이
    //  여러 슬라이스를 함께 건드려야 하는 흐름은 본 클래스에 모아 둔다.
    //  (단일 슬라이스의 mutation 은 슬라이스 멤버의 action 메서드를 직접 호출.)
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
