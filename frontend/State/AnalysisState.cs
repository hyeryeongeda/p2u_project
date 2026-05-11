using System.Collections.ObjectModel;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;

namespace frontend.State;

/// <summary>
/// 분석/UI 생성 도메인 슬라이스.
///
/// 보유 상태
///   • IsAnalyzing — 현재 in-flight 분석이 있는가
///   • AnalysisProgress / AnalysisStage / IsAnalysisProgressIndeterminate — 진행률/단계/indeterminate 표시
///   • AnalysisResult — 분석 결과
///   • PendingDrawings — 업로드 직후 ~ 분석 중인 "로컬" 도면들의 ObservableCollection
///   • SimulateNextAnalysisFailure — 디버그용 1회성 실패 시뮬레이션 토글
///
/// 외부 mutation 은 본 클래스의 action 메서드(BeginAnalysis / UpdateProgress / CompleteAnalysis / FailAnalysis / CancelAnalysis / Reset) 를 통해 일어난다.
/// </summary>
public sealed class AnalysisState : ObservableObject
{
    private bool _isAnalyzing;
    private bool _isAnalysisProgressIndeterminate;
    private int _analysisProgress;
    private AnalysisProgressStage _analysisStage = AnalysisProgressStage.Preparing;
    private AnalysisResult? _analysisResult;
    private bool _simulateNextAnalysisFailure;

    public bool IsAnalyzing
    {
        get => _isAnalyzing;
        set => SetProperty(ref _isAnalyzing, value);
    }

    public bool IsAnalysisProgressIndeterminate
    {
        get => _isAnalysisProgressIndeterminate;
        set => SetProperty(ref _isAnalysisProgressIndeterminate, value);
    }

    public int AnalysisProgress
    {
        get => _analysisProgress;
        set => SetProperty(ref _analysisProgress, value);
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

    /// <summary>
    /// 업로드 직후 ~ 분석 중인 "로컬" 도면들. 백엔드 도면 목록에 아직 반영되기 전에도
    /// 대시보드에 즉시 "생성 중" 행으로 노출되도록 별도로 추적한다.
    /// HomeViewModel 이 CollectionChanged 를 구독해 실시간 반영한다.
    /// </summary>
    public ObservableCollection<DrawingListItem> PendingDrawings { get; } = new();

    /// <summary>다음 분석에서 강제로 실패를 시뮬레이션할지 여부(디버그 토글). UI 가 직접 토글 가능하도록 setter 공개.</summary>
    public bool SimulateNextAnalysisFailure
    {
        get => _simulateNextAnalysisFailure;
        set => SetProperty(ref _simulateNextAnalysisFailure, value);
    }

    // ============ Actions ============

    /// <summary>분석 시작 atomic 전이. Progress/Stage/Indeterminate/Result/Analyzing 을 일관된 시작 상태로 세팅.</summary>
    public void BeginAnalysis()
    {
        IsAnalyzing = true;
        IsAnalysisProgressIndeterminate = true;
        AnalysisProgress = 0;
        AnalysisStage = AnalysisProgressStage.Uploading;
        AnalysisResult = null;
    }

    /// <summary>진행 콜백을 받아 Progress/Stage/Indeterminate 를 한 번에 반영.</summary>
    public void UpdateProgress(AnalysisProgressUpdate update)
    {
        AnalysisProgress = update.Progress;
        AnalysisStage = update.Stage;
        IsAnalysisProgressIndeterminate = update.IsIndeterminate;
    }

    /// <summary>분석 성공 종료. Result/Progress=100/Stage=Completed/Analyzing=false 를 atomic 으로 세팅.</summary>
    public void CompleteAnalysis(AnalysisResult result)
    {
        AnalysisResult = result;
        AnalysisProgress = 100;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Completed;
        IsAnalyzing = false;
    }

    /// <summary>분석 실패 종료. Stage=Failed/Analyzing=false. 호출자는 NotificationState 에 에러 메시지를 별도로 세팅.</summary>
    public void FailAnalysis()
    {
        IsAnalyzing = false;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Failed;
    }

    /// <summary>분석 명시적 취소. Stage 는 Preparing 으로 되돌려 다음 시작에 영향을 주지 않게 한다.</summary>
    public void CancelAnalysis()
    {
        IsAnalyzing = false;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Preparing;
    }

    /// <summary>모든 분석 상태를 초기값으로(새 워크플로우 진입 시 사용).</summary>
    public void Reset()
    {
        IsAnalyzing = false;
        AnalysisProgress = 0;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Preparing;
        AnalysisResult = null;
    }

    /// <summary>1회성 실패 시뮬레이션 토글을 소비(=현재 값을 읽고 false 로 비운다).</summary>
    public bool ConsumeFailureSimulation()
    {
        bool value = _simulateNextAnalysisFailure;
        SimulateNextAnalysisFailure = false;
        return value;
    }
}
