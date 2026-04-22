using System;
using System.Collections.Generic;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.Services.Api;
using frontend.Services.Analysis.Dtos;

namespace frontend.Services.Analysis;

public sealed class AnalysisApiService : IAnalysisService
{
    private const string DrawingsPath = "/api/v1/drawings";
    private readonly ApiClient _apiClient;
    private readonly TimeSpan _pollingInterval;
    private readonly int _maxPollingAttempts;

    public AnalysisApiService(
        ApiClient apiClient,
        TimeSpan? pollingInterval = null,
        int maxPollingAttempts = 300)
    {
        _apiClient = apiClient;
        _pollingInterval = pollingInterval ?? TimeSpan.FromSeconds(2);
        _maxPollingAttempts = maxPollingAttempts;
    }

    public async Task<AnalysisResult> AnalyzeAsync(
        DrawingFile drawingFile,
        Action<int, string> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        ArgumentNullException.ThrowIfNull(progressCallback);

        if (!File.Exists(drawingFile.FilePath))
        {
            throw new FileNotFoundException("선택한 도면 파일을 찾을 수 없습니다.", drawingFile.FilePath);
        }

        progressCallback(0, "도면 파일을 업로드하고 있습니다.");

        DrawingUploadResponseDto uploadResponse = await ExecuteAsync(
            DrawingApiOperation.Upload,
            () => _apiClient.PostMultipartAsync<DrawingUploadResponseDto>(
                $"{DrawingsPath}/upload",
                drawingFile.FilePath,
                cancellationToken));

        string drawingId = DrawingApiResultMapper.GetDrawingId(uploadResponse);

        progressCallback(20, "업로드가 완료되었습니다. 분석 실행을 요청하고 있습니다.");

        await ExecuteAsync(
            DrawingApiOperation.Run,
            () => _apiClient.PostAsync<DrawingRunResponseDto>(
                $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/run",
                cancellationToken));

        progressCallback(35, "분석 상태를 확인하고 있습니다.");

        await PollUntilCompletedAsync(drawingId, progressCallback, cancellationToken);

        progressCallback(95, "분석 결과를 불러오고 있습니다.");

        DrawingResultResponseDto resultResponse = await ExecuteAsync(
            DrawingApiOperation.Result,
            () => _apiClient.GetAsync<DrawingResultResponseDto>(
                $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/result",
                cancellationToken));

        AnalysisResult analysisResult = DrawingApiResultMapper.ToAnalysisResult(drawingId, resultResponse);
        progressCallback(100, "분석 결과 조회가 완료되었습니다.");
        return analysisResult;
    }

    public async Task<IReadOnlyList<DrawingSummaryDto>> GetDrawingsAsync(CancellationToken cancellationToken)
    {
        DrawingsListResponseDto response = await ExecuteAsync(
            DrawingApiOperation.List,
            () => _apiClient.GetAsync<DrawingsListResponseDto>(DrawingsPath, cancellationToken));

        return DrawingApiResultMapper.ToDrawingSummaries(response);
    }

    public Task<DrawingSummaryDto> GetDrawingAsync(string drawingId, CancellationToken cancellationToken)
    {
        return ExecuteAsync(
            DrawingApiOperation.Detail,
            () => _apiClient.GetAsync<DrawingSummaryDto>(
                $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}",
                cancellationToken));
    }

    public Task DeleteDrawingAsync(string drawingId, CancellationToken cancellationToken)
    {
        return ExecuteAsync(
            DrawingApiOperation.Delete,
            () => _apiClient.DeleteAsync(
                $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}",
                cancellationToken));
    }

    private async Task PollUntilCompletedAsync(
        string drawingId,
        Action<int, string> progressCallback,
        CancellationToken cancellationToken)
    {
        for (int attempt = 1; attempt <= _maxPollingAttempts; attempt++)
        {
            DrawingStatusResponseDto statusResponse = await ExecuteAsync(
                DrawingApiOperation.Status,
                () => _apiClient.GetAsync<DrawingStatusResponseDto>(
                    $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/status",
                    cancellationToken));

            string status = DrawingApiResultMapper.GetStatus(statusResponse);
            AnalysisStatusState state = ParseStatus(status);
            int progress = ResolveProgress(state, DrawingApiResultMapper.GetProgress(statusResponse));
            string message = DrawingApiResultMapper.GetStatusMessage(statusResponse)
                ?? BuildStatusMessage(state, status);

            progressCallback(progress, message);

            if (state == AnalysisStatusState.Completed)
            {
                return;
            }

            if (state == AnalysisStatusState.Failed)
            {
                throw new InvalidOperationException(message);
            }

            await Task.Delay(_pollingInterval, cancellationToken);
        }

        throw new TimeoutException("분석 상태 조회 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.");
    }

    private static async Task<T> ExecuteAsync<T>(DrawingApiOperation operation, Func<Task<T>> action)
    {
        try
        {
            return await action();
        }
        catch (ApiException exception)
        {
            throw new InvalidOperationException(ApiErrorMessageMapper.ToUserMessage(operation, exception), exception);
        }
    }

    private static async Task ExecuteAsync(DrawingApiOperation operation, Func<Task> action)
    {
        try
        {
            await action();
        }
        catch (ApiException exception)
        {
            throw new InvalidOperationException(ApiErrorMessageMapper.ToUserMessage(operation, exception), exception);
        }
    }

    private static AnalysisStatusState ParseStatus(string status)
    {
        string normalized = status.Trim().ToLowerInvariant()
            .Replace("_", string.Empty, StringComparison.Ordinal)
            .Replace("-", string.Empty, StringComparison.Ordinal)
            .Replace(" ", string.Empty, StringComparison.Ordinal);

        return normalized switch
        {
            "completed" or "complete" or "done" or "success" or "succeeded" or "finished" => AnalysisStatusState.Completed,
            "failed" or "fail" or "error" or "errored" or "canceled" or "cancelled" => AnalysisStatusState.Failed,
            "running" or "processing" or "analyzing" or "inprogress" or "started" => AnalysisStatusState.Running,
            "queued" or "pending" or "waiting" or "created" or "uploaded" or "ready" => AnalysisStatusState.Pending,
            _ => AnalysisStatusState.Unknown
        };
    }

    private static int ResolveProgress(AnalysisStatusState state, int? apiProgress)
    {
        if (apiProgress.HasValue)
        {
            return Math.Clamp(apiProgress.Value, 35, state == AnalysisStatusState.Completed ? 95 : 90);
        }

        return state switch
        {
            AnalysisStatusState.Pending => 35,
            AnalysisStatusState.Running => 65,
            AnalysisStatusState.Completed => 95,
            AnalysisStatusState.Failed => 0,
            _ => 50
        };
    }

    private static string BuildStatusMessage(AnalysisStatusState state, string rawStatus)
    {
        return state switch
        {
            AnalysisStatusState.Pending => "분석 작업이 대기 중입니다.",
            AnalysisStatusState.Running => "분석이 진행 중입니다.",
            AnalysisStatusState.Completed => "분석이 완료되었습니다.",
            AnalysisStatusState.Failed => "분석 처리 중 오류가 발생했습니다.",
            _ => $"분석 상태를 확인하고 있습니다. 상태: {rawStatus}"
        };
    }

    private enum AnalysisStatusState
    {
        Unknown,
        Pending,
        Running,
        Completed,
        Failed
    }
}
