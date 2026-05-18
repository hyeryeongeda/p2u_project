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
    private string? _analysisProgressStep = AnalysisProgressStepMapper.Preparing;
    private AnalysisResult? _analysisResult;
    private bool _simulateNextAnalysisFailure;

    public bool IsAnalyzing
    {
        get => _isAnalyzing;
        private set => SetProperty(ref _isAnalyzing, value);
    }

    public bool IsAnalysisProgressIndeterminate
    {
        get => _isAnalysisProgressIndeterminate;
        private set => SetProperty(ref _isAnalysisProgressIndeterminate, value);
    }

    public int AnalysisProgress
    {
        get => _analysisProgress;
        private set => SetProperty(ref _analysisProgress, value);
    }

    public AnalysisProgressStage AnalysisStage
    {
        get => _analysisStage;
        private set => SetProperty(ref _analysisStage, value);
    }

    public string? AnalysisProgressStep
    {
        get => _analysisProgressStep;
        private set => SetProperty(ref _analysisProgressStep, AnalysisProgressStepMapper.Normalize(value));
    }

    public AnalysisResult? AnalysisResult
    {
        get => _analysisResult;
        private set => SetProperty(ref _analysisResult, value);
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
    /// <param name="initialStage">시작 단계. 새 업로드는 Uploading(기본), 기존 도면 재요청은 RequestingAnalysis, 기존 도면 폴링 재개는 Analyzing.</param>
    public void BeginAnalysis(AnalysisProgressStage initialStage = AnalysisProgressStage.Uploading)
    {
        IsAnalyzing = true;
        IsAnalysisProgressIndeterminate = true;
        AnalysisProgress = 0;
        AnalysisStage = initialStage;
        AnalysisProgressStep = initialStage switch
        {
            AnalysisProgressStage.Uploading => AnalysisProgressStepMapper.Uploading,
            AnalysisProgressStage.RequestingAnalysis => AnalysisProgressStepMapper.Preparing,
            AnalysisProgressStage.Analyzing => AnalysisProgressStepMapper.Preparing,
            _ => AnalysisProgressStepMapper.Preparing
        };
        AnalysisResult = null;
    }

    /// <summary>진행 콜백을 받아 Progress/Stage/Indeterminate 를 한 번에 반영.</summary>
    public void UpdateProgress(AnalysisProgressUpdate update)
    {
        AnalysisProgress = DrawingProgressNormalizer.PreserveNonDecreasingProgress(
            update.Stage,
            AnalysisProgress,
            update.Progress);
        AnalysisStage = update.Stage;
        AnalysisProgressStep = update.ProgressStep;
        IsAnalysisProgressIndeterminate = update.IsIndeterminate;
    }

    /// <summary>분석 성공 종료. Result/Progress=100/Stage=Completed/Analyzing=false 를 atomic 으로 세팅.</summary>
    public void CompleteAnalysis(AnalysisResult result)
    {
        AnalysisResult = result;
        AnalysisProgress = 100;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Completed;
        AnalysisProgressStep = AnalysisProgressStepMapper.Completed;
        IsAnalyzing = false;
    }

    /// <summary>분석 실패 종료. Stage=Failed/Analyzing=false. 호출자는 NotificationState 에 에러 메시지를 별도로 세팅.</summary>
    public void FailAnalysis()
    {
        IsAnalyzing = false;
        AnalysisProgress = 0;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Failed;
        AnalysisProgressStep = AnalysisProgressStepMapper.Failed;
    }

    /// <summary>분석 명시적 취소. Stage 는 Preparing 으로 되돌려 다음 시작에 영향을 주지 않게 한다.</summary>
    public void CancelAnalysis()
    {
        IsAnalyzing = false;
        AnalysisProgress = 0;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Preparing;
        AnalysisProgressStep = AnalysisProgressStepMapper.Preparing;
    }

    /// <summary>
    /// 클라이언트 폴링은 중단하지만 서버는 분석을 계속 진행 중인 상태로 표시.
    /// AnalysisRunner 가 ResumeExisting 진행 중 UserNavigation 으로 취소된 경우 사용된다.
    /// (IsAnalyzing=false 로 두어 in-flight 가드를 해제하면서, Stage=Analyzing 으로 카드의 "처리 중" 표시는 유지.)
    /// </summary>
    public void LeaveAsBackgroundProcessing()
    {
        IsAnalyzing = false;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Analyzing;
        AnalysisProgressStep = null;
    }

    /// <summary>
    /// 진행 중과 무관한 stage 만의 강제 갱신(예: HomeViewModel 의 기존 도면 진입 흐름 일부).
    /// 일반적인 분석 라이프사이클 전이는 BeginAnalysis / CompleteAnalysis / FailAnalysis / CancelAnalysis 를 사용한다.
    /// </summary>
    public void SetStage(AnalysisProgressStage stage) => AnalysisStage = stage;

    /// <summary>
    /// 분석 라이프사이클(IsAnalyzing) 은 건드리지 않고 표시 상태(stage/progress/indeterminate) 만 한 번에 갱신.
    /// 진행 화면이 비정상 진입(예: 추적할 분석이 없음) 같이 안내성 표시가 필요한 경우 사용.
    /// </summary>
    public void ApplyDisplayState(AnalysisProgressStage stage, int progress, bool indeterminate)
    {
        AnalysisStage = stage;
        AnalysisProgress = progress;
        IsAnalysisProgressIndeterminate = indeterminate;
        AnalysisProgressStep = null;
    }

    /// <summary>모든 분석 상태를 초기값으로(새 워크플로우 진입 시 사용).</summary>
    public void Reset()
    {
        IsAnalyzing = false;
        AnalysisProgress = 0;
        IsAnalysisProgressIndeterminate = false;
        AnalysisStage = AnalysisProgressStage.Preparing;
        AnalysisProgressStep = AnalysisProgressStepMapper.Preparing;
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
