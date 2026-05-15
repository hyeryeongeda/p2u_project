using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.State;

namespace frontend.Services.Analysis;

/// <summary>
/// 단일 in-flight 분석을 실행하고 추가 요청을 큐잉하는 세션 레벨 서비스.
/// AnalysisProgressViewModel / UploadViewModel 의 화면 라이프사이클과 분리되어 있어
/// 사용자가 다른 화면으로 이동해도 분석이 계속 진행된다.
///
/// 큐 동작
///   • 진행 중 분석이 없으면 EnqueueOrStart 는 즉시 분석을 시작한다.
///   • 진행 중이면 큐의 끝에 쌓이고, 현재 분석이 끝나면 자동으로 다음이 시작된다.
///   • CancelCurrent 는 현재 진행 중인 분석만 취소한다(큐는 그대로 유지).
/// </summary>
public interface IAnalysisRunner
{
    /// <summary>현재 in-flight 분석이 있는지 여부. <see cref="AnalysisState.IsAnalyzing"/> 과 동기화된다.</summary>
    bool IsRunning { get; }

    /// <summary>대기 큐에 쌓여 있는 요청 수.</summary>
    int QueuedCount { get; }

    /// <summary>
    /// 새 분석을 즉시 시작하거나 큐에 추가한다.
    /// </summary>
    /// <param name="drawingFile">분석 대상 파일.</param>
    /// <param name="pendingItem">대시보드에 "생성 중/대기 중" 으로 노출할 목록 항목.</param>
    /// <returns>즉시 시작되었으면 true, 큐에 추가되었으면 false.</returns>
    bool EnqueueOrStart(
        DrawingFile drawingFile,
        DrawingListItem pendingItem,
        string? analysisModelKey = null,
        string? drawingTitle = null);

    bool ResumeExisting(DrawingListItem drawingItem, bool requestRun);

    /// <summary>현재 진행 중인 분석을 취소한다(큐의 다음 항목은 정상적으로 시작된다).</summary>
    void CancelCurrent(AnalysisCancellationReason reason = AnalysisCancellationReason.UserRequest);

    Task CancelCurrentAsync(
        AnalysisCancellationReason reason = AnalysisCancellationReason.UserRequest,
        CancellationToken cancellationToken = default);
}
