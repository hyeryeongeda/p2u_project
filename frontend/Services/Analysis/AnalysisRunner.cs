using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using frontend.Models;
using frontend.State;

namespace frontend.Services.Analysis;

/// <summary>
/// <see cref="IAnalysisRunner"/> 의 기본 구현.
///
/// 책임
///   1) 한 번에 한 건만 in-flight 분석. 추가 요청은 큐에 쌓이고, 현재 분석이 끝나면 자동으로 다음을 시작.
///   2) 진행 콜백을 UI 스레드 위에서 AppSession 으로 그대로 흘려보냄(VM 의 생사와 무관).
///   3) 분석이 성공으로 끝나면 NotificationState.PendingCompletionToast 를 세팅하여 HomeView 가 토스트를 띄울 수 있게 함.
///   4) 명시적 취소(CancelCurrent) 만 분석을 중단시키고, 화면 이동은 분석에 영향을 주지 않음.
/// </summary>
public sealed class AnalysisRunner : IAnalysisRunner
{
    private const int ServerCancelTimeoutSeconds = 15;

    private readonly IAnalysisService _analysisService;
    private readonly AppSession _session;
    private readonly Queue<QueuedRequest> _queue = new();
    private readonly object _gate = new();

    private CancellationTokenSource? _currentCts;
    private AnalysisCancellationReason _currentCancellationReason = AnalysisCancellationReason.None;
    private Exception? _lastCancellationError;
    private bool _isRunning;

    public AnalysisRunner(IAnalysisService analysisService, AppSession session)
    {
        _analysisService = analysisService ?? throw new ArgumentNullException(nameof(analysisService));
        _session = session ?? throw new ArgumentNullException(nameof(session));
    }

    public bool IsRunning => _isRunning;

    public int QueuedCount
    {
        get
        {
            lock (_gate) { return _queue.Count; }
        }
    }

    public bool EnqueueOrStart(
        DrawingFile drawingFile,
        DrawingListItem pendingItem,
        string? analysisModelKey = null,
        string? drawingTitle = null)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        ArgumentNullException.ThrowIfNull(pendingItem);

        QueuedRequest request = new(drawingFile, pendingItem, analysisModelKey, FirstNotEmpty(drawingTitle, pendingItem.Title));

        lock (_gate)
        {
            if (_isRunning)
            {
                _queue.Enqueue(request);
                // 큐잉된 항목의 카드 상태를 "대기 중" 으로 표시(처리 상태와 구분하기 위해).
                Dispatch(() =>
                {
                    pendingItem.CurrentStepText = "대기 중...";
                    pendingItem.Progress = 0;
                });
                return false;
            }

            _isRunning = true;
        }

        // 큐 잠금 밖에서 시작(시작 자체는 await 이 없는 동기 경로지만, 콜백/세션 변경은 UI 스레드에서 해야 함).
        StartInternal(request);
        return true;
    }

    public bool ResumeExisting(DrawingListItem drawingItem, bool requestRun)
    {
        ArgumentNullException.ThrowIfNull(drawingItem);

        if (string.IsNullOrWhiteSpace(drawingItem.Id)
            || drawingItem.Id.StartsWith("local-", StringComparison.OrdinalIgnoreCase)
            || !Guid.TryParse(drawingItem.Id, out _))
        {
            return false;
        }

        ExistingRequest request = new(drawingItem, requestRun);

        lock (_gate)
        {
            if (_isRunning)
            {
                return false;
            }

            _isRunning = true;
        }

        StartExistingInternal(request);
        return true;
    }

    public void CancelCurrent(AnalysisCancellationReason reason = AnalysisCancellationReason.UserRequest)
    {
        CancellationTokenSource? cts;
        lock (_gate)
        {
            cts = _currentCts;
            _currentCancellationReason = reason;
        }

        if (cts is null) { return; }

        try { cts.Cancel(); }
        catch (ObjectDisposedException) { /* already disposed */ }
    }

    public async Task CancelCurrentAsync(
        AnalysisCancellationReason reason = AnalysisCancellationReason.UserRequest,
        CancellationToken cancellationToken = default)
    {
        CancellationTokenSource? observedCts;
        lock (_gate)
        {
            observedCts = _currentCts;
            _lastCancellationError = null;
        }

        CancelCurrent(reason);

        if (observedCts is null)
        {
            return;
        }

        while (true)
        {
            cancellationToken.ThrowIfCancellationRequested();

            lock (_gate)
            {
                if (!ReferenceEquals(_currentCts, observedCts))
                {
                    if (_lastCancellationError is not null)
                    {
                        throw _lastCancellationError;
                    }

                    return;
                }
            }

            await Task.Delay(100, cancellationToken);
        }
    }

    // ---------------- 내부 ----------------

    private void StartInternal(QueuedRequest request)
    {
        CancellationTokenSource cts = new();
        lock (_gate)
        {
            _currentCts = cts;
            _currentCancellationReason = AnalysisCancellationReason.None;
        }

        // UI 스레드에서 세션 초기 상태 세팅(콜백 출처가 어디든 통일된 UI 갱신을 보장).
        Dispatch(() =>
        {
            _session.Workflow.SelectFile(request.File);
            _session.Workflow.AttachDrawingItem(request.PendingItem);
            _session.ResetResults();
            _session.Analysis.BeginAnalysis(AnalysisProgressStage.Uploading);
            _session.Notifications.SetStatus("도면 파일을 업로드하는 중입니다...");
            _session.Notifications.ClearTransient();
        });

        // 진짜 백그라운드 실행. await 하지 않으므로 호출자(보통 UploadViewModel) 는 즉시 리턴된다.
        _ = RunPipelineAsync(request, cts);
    }

    private void StartExistingInternal(ExistingRequest request)
    {
        CancellationTokenSource cts = new();
        lock (_gate)
        {
            _currentCts = cts;
            _currentCancellationReason = AnalysisCancellationReason.None;
        }

        Dispatch(() =>
        {
            _session.Workflow.AttachDrawingItem(request.Item);
            _session.ResetResults();
            _session.Analysis.BeginAnalysis(request.RequestRun
                ? AnalysisProgressStage.RequestingAnalysis
                : AnalysisProgressStage.Analyzing);
            _session.Notifications.SetStatus(request.RequestRun
                ? "기존 도면의 분석을 다시 요청하는 중입니다..."
                : "기존 도면의 분석 상태를 확인하는 중입니다...");
            _session.Notifications.ClearTransient();
        });

        RenderDiagnosticsLogger.LogAnalysisFlowTrace(
            request.RequestRun ? "retry-existing" : "resume-processing",
            request.Item,
            request.RequestRun
                ? "POST /api/v1/drawings/{id}/run -> GET /api/v1/drawings/{id}/status"
                : "GET /api/v1/drawings/{id}/status",
            willCallUpload: false,
            willCallRun: request.RequestRun,
            willPollStatus: true,
            willFetchResult: true,
            navigationTarget: "AnalysisRunner",
            reason: request.RequestRun ? "explicit-retry-existing-id" : "existing-processing-id");

        _ = RunExistingPipelineAsync(request, cts);
    }

    private async Task RunPipelineAsync(QueuedRequest request, CancellationTokenSource cts)
    {
        bool succeeded = false;
        AnalysisResult? result = null;
        Exception? error = null;
        AnalysisCancellationReason cancellationReason = AnalysisCancellationReason.None;
        CancelCleanupResult cancelCleanup = CancelCleanupResult.None;

        try
        {
            result = await _analysisService.AnalyzeAsync(
                request.File,
                update => OnProgress(request.PendingItem, update),
                simulateFailure: _session.Analysis.SimulateNextAnalysisFailure,
                cancellationToken: cts.Token,
                analysisModelKey: request.AnalysisModelKey,
                drawingTitle: request.DrawingTitle);

            succeeded = true;
        }
        catch (OperationCanceledException)
        {
            // 명시적 취소: 사용자가 Cancel 버튼을 눌렀거나, 외부에서 CancelCurrent() 호출.
            error = null;
            cancellationReason = GetCurrentCancellationReason();
            string? cancelDrawingId = cancellationReason == AnalysisCancellationReason.UserRequest
                ? ResolveServerDrawingId(request.PendingItem)
                : null;
            bool willCallCancelApi = !string.IsNullOrWhiteSpace(cancelDrawingId);
            RenderDiagnosticsLogger.LogAnalysisCancelTrace(
                "polling-cancel",
                request.PendingItem,
                cancellationReason.ToString(),
                willCallServerCancel: willCallCancelApi,
                serverCancelEndpoint: willCallCancelApi ? BuildCancelEndpoint(cancelDrawingId) : "none",
                willDeleteRow: false,
                note: willCallCancelApi
                    ? "OperationCanceledException stopped the client pipeline token; POST cancel will mark the server drawing as cancelled."
                    : "OperationCanceledException stopped the client pipeline token before a server drawing id was available.");

            if (cancellationReason == AnalysisCancellationReason.UserRequest)
            {
                cancelCleanup = await CleanupAfterUserCancellationAsync(request.PendingItem);
            }
        }
        catch (Exception ex)
        {
            error = ex;
        }

        // 결과 적용은 UI 스레드.
        Dispatch(() =>
        {
            // SimulateNextAnalysisFailure 는 1회용이라 사용 후 해제.
            _session.Analysis.ConsumeFailureSimulation();

            if (succeeded && result is not null)
            {
                DrawingListItem completedItem = ResolveCompletedDrawingItem(request.PendingItem, result);

                _session.Analysis.CompleteAnalysis(result);
                _session.Workflow.AttachDrawingItem(completedItem);
                _session.Notifications.SetStatus("분석이 완료되었습니다.");
                _session.Notifications.ClearError();
                _session.Notifications.SetConfirmation($"{result.ReviewIssues.Count}개의 검토 항목이 준비되었습니다.");
                _session.Save.MarkUnsaved();

                // 카드 상태를 완료로 마무리(HomeViewModel.SyncProcessingStateFromSession 가 추가로 정리해도 안전).
                completedItem.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Completed);
                completedItem.Progress = 100;
                completedItem.CurrentStepText = string.Empty;
                ReplacePendingDrawing(request.PendingItem, completedItem);

                // HomeView 가 활성/비활성 어디든 한 번만 토스트를 띄울 수 있도록 단일 신호로 박는다.
                int symbolCount = result.Symbols?.Count ?? 0;
                bool autoSaved = !string.IsNullOrWhiteSpace(result.DrawingId);
                _session.Notifications.PushCompletionToast(new CompletionToastInfo(completedItem, symbolCount, autoSaved));
            }
            else if (error is null)
            {
                // 취소: 진행 화면이 있다면 자체 메시지를 띄울 수 있도록 세션 상태를 잠잠하게 정리.
                _session.Analysis.CancelAnalysis();
                ApplyCancellationOutcome(request.PendingItem, cancelCleanup, "분석이 취소되었습니다.");
            }
            else
            {
                _session.Analysis.FailAnalysis();
                _session.Notifications.SetError(BuildFailureMessage(error));

                request.PendingItem.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Failed);
                request.PendingItem.Progress = 0;
                request.PendingItem.CurrentStepText = "처리 실패";
            }
        });

        // CTS 정리.
        lock (_gate)
        {
            if (_currentCts == cts) { _currentCts = null; }
            _currentCancellationReason = AnalysisCancellationReason.None;
        }
        try { cts.Dispose(); } catch (ObjectDisposedException) { }

        // 큐의 다음 항목 처리.
        QueuedRequest? next = null;
        lock (_gate)
        {
            if (_queue.Count > 0)
            {
                next = _queue.Dequeue();
                _isRunning = true; // 이미 true 이지만 명시.
            }
            else
            {
                _isRunning = false;
            }
        }

        if (next is not null)
        {
            StartInternal(next);
        }
    }

    private async Task RunExistingPipelineAsync(ExistingRequest request, CancellationTokenSource cts)
    {
        bool succeeded = false;
        AnalysisResult? result = null;
        Exception? error = null;
        AnalysisCancellationReason cancellationReason = AnalysisCancellationReason.None;
        CancelCleanupResult cancelCleanup = CancelCleanupResult.None;

        try
        {
            result = request.RequestRun
                ? await _analysisService.RunExistingAnalysisAsync(
                    request.Item.Id,
                    FirstNotEmpty(request.Item.InputFormat, Path.GetExtension(request.Item.FileName)) ?? string.Empty,
                    OnProgress,
                    cts.Token)
                : await _analysisService.ResumeAnalysisAsync(
                    request.Item.Id,
                    OnProgress,
                    cts.Token);

            succeeded = true;
        }
        catch (OperationCanceledException)
        {
            error = null;
            cancellationReason = GetCurrentCancellationReason();
            string? cancelDrawingId = cancellationReason == AnalysisCancellationReason.UserRequest
                ? ResolveServerDrawingId(request.Item)
                : null;
            bool willCallCancelApi = !string.IsNullOrWhiteSpace(cancelDrawingId);
            RenderDiagnosticsLogger.LogAnalysisCancelTrace(
                "polling-cancel",
                request.Item,
                cancellationReason.ToString(),
                willCallServerCancel: willCallCancelApi,
                serverCancelEndpoint: willCallCancelApi ? BuildCancelEndpoint(cancelDrawingId) : "none",
                willDeleteRow: false,
                note: willCallCancelApi
                    ? "OperationCanceledException stopped status polling; POST cancel will mark the server drawing as cancelled."
                    : "OperationCanceledException stopped status polling without a deletable server drawing id.");

            if (cancellationReason == AnalysisCancellationReason.UserRequest)
            {
                cancelCleanup = await CleanupAfterUserCancellationAsync(request.Item);
            }
        }
        catch (Exception ex)
        {
            error = ex;
        }

        Dispatch(() =>
        {
            if (succeeded && result is not null)
            {
                _session.Analysis.CompleteAnalysis(result);
                _session.Notifications.SetStatus("분석이 완료되었습니다.");
                _session.Notifications.ClearError();
                _session.Notifications.SetConfirmation($"{result.ReviewIssues.Count}개의 검토 항목이 준비되었습니다.");
                _session.Save.MarkUnsaved();

                request.Item.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Completed);
                request.Item.Progress = 100;
                request.Item.CurrentStepText = string.Empty;

                int symbolCount = result.Symbols?.Count ?? 0;
                bool autoSaved = !string.IsNullOrWhiteSpace(result.DrawingId);
                _session.Notifications.PushCompletionToast(new CompletionToastInfo(request.Item, symbolCount, autoSaved));
            }
            else if (error is null)
            {
                if (cancellationReason == AnalysisCancellationReason.UserNavigation)
                {
                    // 사용자가 폴링 화면을 떠난 케이스: 서버는 분석을 계속 진행 중이므로 카드 상태는 "처리 중" 으로 유지.
                    request.Item.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Processing);
                    request.Item.CurrentStepText = string.Empty;
                    _session.Analysis.LeaveAsBackgroundProcessing();
                    _session.Notifications.SetStatus("서버 처리 상태 확인을 일시 중지했습니다. 도면은 서버에서 계속 처리 중입니다.");
                    _session.Notifications.ClearError();
                    RenderDiagnosticsLogger.LogAnalysisLoopTrace(
                        "polling-cancel",
                        request.Item,
                        request.RequestRun ? "retry" : "dashboard click",
                        request.RequestRun,
                        willCallUpload: false,
                        willCallRun: request.RequestRun,
                        willPollStatus: true,
                        cancellationReason: cancellationReason.ToString(),
                        latestServerStatus: "unknown",
                        latestServerProgress: null,
                        displayedProgress: _session.Analysis.AnalysisProgress,
                        displayedStageText: _session.Analysis.AnalysisStage.ToString(),
                        nextNavigationTarget: "HomeViewModel");
                    return;
                }

                _session.Analysis.CancelAnalysis();
                ApplyCancellationOutcome(request.Item, cancelCleanup, "분석 상태 확인이 취소되었습니다.");
            }
            else
            {
                _session.Analysis.FailAnalysis();
                _session.Notifications.SetError(BuildFailureMessage(error));

                request.Item.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Failed);
                request.Item.Progress = 0;
                request.Item.CurrentStepText = "처리 실패";
            }
        });

        lock (_gate)
        {
            if (_currentCts == cts) { _currentCts = null; }
            _currentCancellationReason = AnalysisCancellationReason.None;
            _isRunning = false;
        }
        try { cts.Dispose(); } catch (ObjectDisposedException) { }
    }

    private void OnProgress(AnalysisProgressUpdate update)
    {
        Dispatch(() =>
        {
            _session.Analysis.UpdateProgress(update);
            _session.Notifications.SetStatus(update.Message);
        });
    }

    private void OnProgress(DrawingListItem pendingItem, AnalysisProgressUpdate update)
    {
        Dispatch(() =>
        {
            if (!string.IsNullOrWhiteSpace(update.ServerDrawingId))
            {
                ResolveUploadedPendingDrawing(pendingItem, update);
            }

            _session.Analysis.UpdateProgress(update);
            _session.Notifications.SetStatus(update.Message);
            pendingItem.CurrentStepText = AnalysisProgressStepMapper.ResolveDashboardText(
                update.ProgressStep,
                update.Stage);
        });
    }

    private static string BuildFailureMessage(Exception exception)
    {
        string message = exception.Message?.Trim() ?? string.Empty;
        if (string.IsNullOrWhiteSpace(message))
        {
            return "분석 처리 중 오류가 발생했습니다. 다시 시도해 주세요.";
        }

        if (message.Contains(" at ", StringComparison.Ordinal)
            || message.Contains("Exception:", StringComparison.OrdinalIgnoreCase)
            || message.Contains("Traceback", StringComparison.OrdinalIgnoreCase))
        {
            return "분석 처리 중 오류가 발생했습니다. 다시 시도해 주세요.";
        }

        return message;
    }

    private static void Dispatch(Action action)
    {
        Application? app = Application.Current;
        if (app is null) { action(); return; }
        if (app.Dispatcher.CheckAccess()) { action(); }
        else { app.Dispatcher.Invoke(action); }
    }

    private AnalysisCancellationReason GetCurrentCancellationReason()
    {
        lock (_gate)
        {
            return _currentCancellationReason == AnalysisCancellationReason.None
                ? AnalysisCancellationReason.UserRequest
                : _currentCancellationReason;
        }
    }

    private async Task<CancelCleanupResult> CleanupAfterUserCancellationAsync(DrawingListItem item)
    {
        string? serverDrawingId = ResolveServerDrawingId(item);
        if (string.IsNullOrWhiteSpace(serverDrawingId))
        {
            return new CancelCleanupResult(false, null, null);
        }

        try
        {
            using CancellationTokenSource deleteCts = new(TimeSpan.FromSeconds(ServerCancelTimeoutSeconds));
            await _analysisService.CancelAnalysisAsync(serverDrawingId, deleteCts.Token);
            return new CancelCleanupResult(true, serverDrawingId, null);
        }
        catch (Exception ex)
        {
            return new CancelCleanupResult(false, serverDrawingId, ex);
        }
    }

    private void ApplyCancellationOutcome(
        DrawingListItem item,
        CancelCleanupResult cleanup,
        string fallbackStatusMessage)
    {
        if (cleanup.DeleteError is not null)
        {
            lock (_gate)
            {
                _lastCancellationError = cleanup.DeleteError;
            }

            _session.Notifications.SetStatus("분석 상태 확인은 중단됐지만 서버 도면 삭제에 실패했습니다.");
            _session.Notifications.SetError(BuildFailureMessage(cleanup.DeleteError));
            return;
        }

        item.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Cancelled);
        item.Progress = 0;
        item.CurrentStepText = "분석 취소";

        _session.Notifications.SetStatus(cleanup.DeletedServerDrawing
            ? "분석이 취소되어 서버 도면을 삭제했습니다."
            : fallbackStatusMessage);
        _session.Notifications.ClearError();
    }

    private void RemoveCanceledDrawingFromSession(DrawingListItem item, string? serverDrawingId)
    {
        string? normalizedServerId = FirstNotEmpty(serverDrawingId);
        List<DrawingListItem> removableItems = _session.Analysis.PendingDrawings
            .Where(pending =>
                ReferenceEquals(pending, item)
                || (!string.IsNullOrWhiteSpace(normalizedServerId)
                    && string.Equals(pending.Id, normalizedServerId, StringComparison.OrdinalIgnoreCase))
                || (IsLocalId(item.Id)
                    && string.Equals(pending.Id, item.Id, StringComparison.OrdinalIgnoreCase)))
            .ToList();

        foreach (DrawingListItem removableItem in removableItems)
        {
            _session.Analysis.PendingDrawings.Remove(removableItem);
        }

        DrawingListItem? currentItem = _session.Workflow.CurrentDrawingItem;
        if (currentItem is not null
            && (ReferenceEquals(currentItem, item)
                || (!string.IsNullOrWhiteSpace(normalizedServerId)
                    && string.Equals(currentItem.Id, normalizedServerId, StringComparison.OrdinalIgnoreCase))
                || (IsLocalId(item.Id)
                    && string.Equals(currentItem.Id, item.Id, StringComparison.OrdinalIgnoreCase))))
        {
            _session.Workflow.ClearDrawingItem();
        }
    }

    private string? ResolveServerDrawingId(DrawingListItem item)
    {
        if (IsServerDrawingId(item.Id))
        {
            return item.Id.Trim();
        }

        DrawingListItem? currentItem = _session.Workflow.CurrentDrawingItem;
        if (currentItem is not null && IsServerDrawingId(currentItem.Id))
        {
            return currentItem.Id.Trim();
        }

        return null;
    }

    private static bool IsServerDrawingId(string? id)
    {
        return !string.IsNullOrWhiteSpace(id)
            && !IsLocalId(id)
            && Guid.TryParse(id, out _);
    }

    private static bool IsLocalId(string? id)
    {
        return !string.IsNullOrWhiteSpace(id)
            && id.StartsWith("local-", StringComparison.OrdinalIgnoreCase);
    }

    private static string BuildCancelEndpoint(string? drawingId)
    {
        return string.IsNullOrWhiteSpace(drawingId)
            ? "none"
            : $"POST /api/v1/drawings/{drawingId.Trim()}/cancel";
    }

    private void ResolveUploadedPendingDrawing(DrawingListItem pendingItem, AnalysisProgressUpdate update)
    {
        string serverDrawingId = update.ServerDrawingId?.Trim() ?? string.Empty;
        if (!Guid.TryParse(serverDrawingId, out _))
        {
            return;
        }

        DrawingListItem serverItem = CreateUploadedServerItem(pendingItem, update, serverDrawingId);
        _session.Workflow.AttachDrawingItem(serverItem);

        ObservableCollection<DrawingListItem> pendingDrawings = _session.Analysis.PendingDrawings;
        int index = pendingDrawings.IndexOf(pendingItem);
        if (index >= 0)
        {
            pendingDrawings.RemoveAt(index);
        }

        RenderDiagnosticsLogger.LogAnalysisFlowTrace(
            "upload-success-pending-resolved",
            serverItem,
            "server row is source of truth after POST /api/v1/drawings/upload",
            willCallUpload: false,
            willCallRun: true,
            willPollStatus: true,
            willFetchResult: true,
            navigationTarget: "AnalysisRunner",
            reason: $"removed-local-pending-id:{pendingItem.Id}");
    }

    private void ReplacePendingDrawing(DrawingListItem previousItem, DrawingListItem nextItem)
    {
        ObservableCollection<DrawingListItem> pendingDrawings = _session.Analysis.PendingDrawings;
        int index = pendingDrawings.IndexOf(previousItem);
        if (index >= 0)
        {
            pendingDrawings.RemoveAt(index);
            if (!pendingDrawings.Any(item => string.Equals(item.Id, nextItem.Id, StringComparison.OrdinalIgnoreCase)))
            {
                pendingDrawings.Insert(index, nextItem);
            }

            return;
        }
    }

    private static DrawingListItem CreateUploadedServerItem(
        DrawingListItem pendingItem,
        AnalysisProgressUpdate update,
        string serverDrawingId)
    {
        string displayName = FirstNotEmpty(
            update.ServerTitle,
            Path.GetFileNameWithoutExtension(update.ServerOriginalFileName ?? string.Empty),
            update.ServerOriginalFileName,
            pendingItem.Title,
            update.ServerDrawingNo,
            serverDrawingId) ?? serverDrawingId;

        return new DrawingListItem
        {
            Id = serverDrawingId,
            Title = displayName,
            CreatedAt = pendingItem.CreatedAt,
            ModifiedAt = DateTime.Now,
            SceneFileName = pendingItem.SceneFileName,
            FileName = FirstNotEmpty(update.ServerOriginalFileName, pendingItem.FileName, displayName) ?? displayName,
            SourceFile = pendingItem.SourceFile,
            InputFormat = pendingItem.InputFormat,
            AnalysisModelKey = pendingItem.AnalysisModelKey,
            OwnerId = pendingItem.OwnerId,
            OwnerName = pendingItem.OwnerName,
            DepartmentName = pendingItem.DepartmentName,
            Scope = pendingItem.Scope,
            Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Uploaded),
            PipelineRoute = pendingItem.PipelineRoute,
            FileSizeBytes = pendingItem.FileSizeBytes
        };
    }

    private static DrawingListItem ResolveCompletedDrawingItem(DrawingListItem pendingItem, AnalysisResult result)
    {
        string drawingId = result.DrawingId.Trim();
        if (!Guid.TryParse(drawingId, out _))
        {
            return pendingItem;
        }

        return new DrawingListItem
        {
            Id = drawingId,
            Title = pendingItem.Title,
            CreatedAt = pendingItem.CreatedAt,
            ModifiedAt = DateTime.Now,
            SceneFileName = pendingItem.SceneFileName,
            FileName = pendingItem.FileName,
            SourceFile = pendingItem.SourceFile,
            InputFormat = pendingItem.InputFormat,
            AnalysisModelKey = pendingItem.AnalysisModelKey,
            OwnerId = pendingItem.OwnerId,
            OwnerName = pendingItem.OwnerName,
            DepartmentName = pendingItem.DepartmentName,
            Scope = pendingItem.Scope,
            Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Completed),
            PipelineRoute = pendingItem.PipelineRoute,
            FileSizeBytes = pendingItem.FileSizeBytes
        };
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value))?.Trim();
    }

    private sealed record QueuedRequest(
        DrawingFile File,
        DrawingListItem PendingItem,
        string? AnalysisModelKey,
        string? DrawingTitle);

    private sealed record ExistingRequest(DrawingListItem Item, bool RequestRun);

    private sealed record CancelCleanupResult(
        bool DeletedServerDrawing,
        string? ServerDrawingId,
        Exception? DeleteError)
    {
        public static CancelCleanupResult None { get; } = new(false, null, null);
    }
}
