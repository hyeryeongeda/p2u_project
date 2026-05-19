using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.Services.Analysis.Dtos;
using frontend.Services.Api;
using frontend.Services.Drawings;
using frontend.State;

namespace frontend.Services.Analysis;

public sealed class AnalysisApiService : IAnalysisService, IDrawingResultService
{
    private const string DrawingsPath = "/api/v1/drawings";
    private const int FailedProgress = 0;
    private const int UploadingProgress = 0;
    private const int RunRequestProgress = 0;
    private const int PollingStartedProgress = 0;
    private const int LoadingResultProgress = 90;
    private const int StatusCompletedProgress = 95;
    private const int CompletedProgress = 100;
    private const int MaxConsecutiveUnknownStatusAttempts = 5;
    private const string DefaultAnalysisModelKey = "default";
    private const string PrecisionAnalysisModelKey = "precision";
    private const string BaselineAnalysisModelKey = "baseline";
    private const string RobustAnalysisModelKey = "robust";
    private const string StrictAnalysisModelKey = "strict";
    private const string OmniAnalysisModelKey = "omni";

    private readonly ApiClient _apiClient;
    private readonly IAuthTokenProvider? _authTokenProvider;
    private readonly AppSession? _session;
    private readonly TimeSpan _pollingInterval;
    private readonly int _maxPollingAttempts;

    private bool HasAccessToken => !string.IsNullOrWhiteSpace(_authTokenProvider?.AccessToken);

    public AnalysisApiService(
        ApiClient apiClient,
        IAuthTokenProvider? authTokenProvider = null,
        AppSession? session = null,
        TimeSpan? pollingInterval = null,
        int maxPollingAttempts = 300)
    {
        _apiClient = apiClient;
        _authTokenProvider = authTokenProvider;
        _session = session;
        _pollingInterval = pollingInterval ?? TimeSpan.FromSeconds(2);
        _maxPollingAttempts = maxPollingAttempts;
    }

    public async Task<AnalysisResult> AnalyzeAsync(
        DrawingFile drawingFile,
        Action<AnalysisProgressUpdate> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken,
        string? analysisModelKey = null,
        string? drawingTitle = null)
    {
        return await UploadAndAnalyzeAsync(
            drawingFile,
            progressCallback,
            simulateFailure,
            cancellationToken,
            analysisModelKey,
            drawingTitle);
    }

    public async Task<AnalysisResult> UploadAndAnalyzeAsync(
        DrawingFile drawingFile,
        Action<AnalysisProgressUpdate> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken,
        string? analysisModelKey = null,
        string? drawingTitle = null)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        ArgumentNullException.ThrowIfNull(progressCallback);

        if (!File.Exists(drawingFile.FilePath))
        {
            throw new FileNotFoundException("선택한 도면 파일을 찾을 수 없습니다.", drawingFile.FilePath);
        }

        string originalFileName = Path.GetFileName(drawingFile.FileName);
        string requestedTitle = ResolveRequestedDrawingTitle(drawingTitle, originalFileName);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.Uploading,
            UploadingProgress,
            "도면 파일을 업로드하는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.Uploading));

        DrawingUploadResponseDto uploadResponse = await ExecuteAsync(
            DrawingApiOperation.Upload,
            () =>
            {
                Dictionary<string, string?> formFields = new()
                {
                    ["original_filename"] = originalFileName,
                    ["title"] = requestedTitle,
                    ["name"] = requestedTitle,
                    ["drawing_name"] = requestedTitle
                };
                RenderDiagnosticsLogger.LogDrawingIdTrace(
                    nameof(AnalysisApiService),
                    "upload-request-fields",
                    ("localFileName", originalFileName),
                    ("multipart.file", originalFileName),
                    ("multipart.original_filename", originalFileName),
                    ("multipart.title", formFields["title"]),
                    ("multipart.name", formFields["name"]),
                    ("multipart.drawing_name", formFields["drawing_name"]));
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "POST",
                    $"{DrawingsPath}/upload",
                    "upload-new",
                    tokenExists: HasAccessToken);
                return _apiClient.PostMultipartAsync<DrawingUploadResponseDto>(
                    $"{DrawingsPath}/upload",
                    drawingFile.FilePath,
                    formFields,
                    cancellationToken);
            });

        string drawingId = DrawingApiResultMapper.GetDrawingId(uploadResponse);
        string? drawingNo = DrawingApiResultMapper.GetUploadDrawingNo(uploadResponse);
        string? originalFilename = DrawingApiResultMapper.GetUploadOriginalFileName(uploadResponse);
        string? uploadTitle = DrawingApiResultMapper.GetUploadTitle(uploadResponse);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.RequestingAnalysis,
            RunRequestProgress,
            "도면 이름을 저장하는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.Preparing));

        string confirmedTitle = await UpdateDrawingTitleAsync(drawingId, requestedTitle, cancellationToken);
        uploadTitle = FirstNotEmpty(confirmedTitle, uploadTitle, requestedTitle);

        RenderDiagnosticsLogger.LogDrawingIdTrace(
            nameof(AnalysisApiService),
            "upload-response",
            ("uploadResponse.id", uploadResponse.Id),
            ("uploadResponse.drawingId", uploadResponse.DrawingId),
            ("uploadResponse.drawing_id", uploadResponse.DrawingIdSnake),
            ("uploadResponse.drawing_no", drawingNo),
            ("uploadResponse.original_filename", originalFilename),
            ("uploadResponse.title", uploadTitle),
            ("confirmedTitle", confirmedTitle),
            ("resolvedDrawingId", drawingId));

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.RequestingAnalysis,
            RunRequestProgress,
            "Requesting analysis...",
            true,
            serverDrawingId: drawingId,
            serverDrawingNo: drawingNo,
            serverOriginalFileName: originalFilename,
            serverTitle: uploadTitle,
            progressStep: AnalysisProgressStepMapper.Preparing));

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.RequestingAnalysis,
            RunRequestProgress,
            "분석을 요청하는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.Preparing));

        RenderDiagnosticsLogger.LogDrawingIdTrace(
            nameof(AnalysisApiService),
            "run-request",
            ("drawing_id", drawingId));

        DrawingRunRequestDto runRequest = CreateRunRequest(drawingFile.Extension, analysisModelKey);

        await ExecuteAsync(
            DrawingApiOperation.Run,
            () =>
            {
                string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/run";
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "POST",
                    path,
                    "upload-new-run",
                    drawingId,
                    tokenExists: HasAccessToken);
                RenderDiagnosticsLogger.LogDrawingIdTrace(
                    nameof(AnalysisApiService),
                    "run-request-body",
                    ("drawing_id", drawingId),
                    ("pipeline_route", runRequest.PipelineRoute),
                    ("engine", runRequest.Engine),
                    ("analysis_model", NormalizeAnalysisModelKey(analysisModelKey) ?? DefaultAnalysisModelKey));
                return _apiClient.PostJsonAsync<DrawingRunRequestDto, DrawingRunResponseDto>(
                    path,
                    runRequest,
                    cancellationToken);
            });

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.Analyzing,
            PollingStartedProgress,
            "AI가 도면을 분석하는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.Preparing));

        await PollUntilCompletedAsync(drawingId, progressCallback, cancellationToken);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.LoadingResult,
            LoadingResultProgress,
            "분석 결과를 불러오는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.ResultReady));

        AnalysisResult analysisResult = await GetAnalysisResultAsync(drawingId, cancellationToken);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.Completed,
            CompletedProgress,
            "분석이 완료되었습니다.",
            false,
            progressStep: AnalysisProgressStepMapper.Completed));

        return analysisResult;
    }

    public async Task<AnalysisResult> ResumeAnalysisAsync(
        string drawingId,
        Action<AnalysisProgressUpdate> progressCallback,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        ArgumentNullException.ThrowIfNull(progressCallback);

        RenderDiagnosticsLogger.LogDrawingIdTrace(
            nameof(AnalysisApiService),
            "resume-existing",
            ("drawing_id", drawingId));

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.Analyzing,
            0,
            "기존 도면의 분석 상태를 확인하는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.Preparing));

        await PollUntilCompletedAsync(drawingId, progressCallback, cancellationToken);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.LoadingResult,
            LoadingResultProgress,
            "분석 결과를 불러오는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.ResultReady));

        AnalysisResult analysisResult = await GetAnalysisResultAsync(drawingId, cancellationToken);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.Completed,
            CompletedProgress,
            "분석이 완료되었습니다.",
            false,
            progressStep: AnalysisProgressStepMapper.Completed));

        return analysisResult;
    }

    public async Task<AnalysisResult> RunExistingAnalysisAsync(
        string drawingId,
        string inputFormat,
        Action<AnalysisProgressUpdate> progressCallback,
        CancellationToken cancellationToken,
        string? analysisModelKey = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        ArgumentNullException.ThrowIfNull(progressCallback);
        inputFormat = inputFormat?.Trim() ?? string.Empty;

        RenderDiagnosticsLogger.LogDrawingIdTrace(
            nameof(AnalysisApiService),
            "run-existing",
            ("drawing_id", drawingId),
            ("input_format", inputFormat));

        DrawingRunRequestDto runRequest = CreateRunRequest(inputFormat, analysisModelKey);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.RequestingAnalysis,
            RunRequestProgress,
            "기존 도면의 분석을 다시 요청하는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.Preparing));

        await ExecuteAsync(
            DrawingApiOperation.Run,
            () =>
            {
                string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/run";
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "POST",
                    path,
                    "retry-existing-run",
                    drawingId,
                    tokenExists: HasAccessToken);
                RenderDiagnosticsLogger.LogDrawingIdTrace(
                    nameof(AnalysisApiService),
                    "run-request-body",
                    ("drawing_id", drawingId),
                    ("pipeline_route", runRequest.PipelineRoute),
                    ("engine", runRequest.Engine),
                    ("analysis_model", NormalizeAnalysisModelKey(analysisModelKey) ?? DefaultAnalysisModelKey));
                return _apiClient.PostJsonAsync<DrawingRunRequestDto, DrawingRunResponseDto>(
                    path,
                    runRequest,
                    cancellationToken);
            });

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.Analyzing,
            PollingStartedProgress,
            "AI가 도면을 분석하는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.Preparing));

        await PollUntilCompletedAsync(drawingId, progressCallback, cancellationToken, requestRun: true);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.LoadingResult,
            LoadingResultProgress,
            "분석 결과를 불러오는 중입니다...",
            true,
            progressStep: AnalysisProgressStepMapper.ResultReady));

        return await GetAnalysisResultAsync(drawingId, cancellationToken);
    }

    public Task<AnalysisResult> OpenExistingDrawingAsync(
        string drawingId,
        CancellationToken cancellationToken)
    {
        return GetAnalysisResultAsync(drawingId, cancellationToken);
    }

    public Task<IReadOnlyList<DrawingSummaryDto>> GetDrawingsAsync(CancellationToken cancellationToken)
    {
        return GetDrawingsAsync(scope: null, cancellationToken);
    }

    public async Task<IReadOnlyList<DrawingSummaryDto>> GetDrawingsAsync(
        string? scope,
        CancellationToken cancellationToken)
    {
        string path = string.IsNullOrWhiteSpace(scope)
            ? DrawingsPath
            : $"{DrawingsPath}?scope={Uri.EscapeDataString(scope.Trim())}";

        ApiResponse<DrawingsListResponseDto> response;
        try
        {
            RenderDiagnosticsLogger.LogEndpointCallTrace(
                nameof(AnalysisApiService),
                "GET",
                path,
                "list-drawings",
                tokenExists: HasAccessToken);
            response = await _apiClient.GetWithStatusAsync<DrawingsListResponseDto>(path, cancellationToken);
        }
        catch (ApiException exception)
        {
            RenderDiagnosticsLogger.LogDrawingListHttpErrorTrace(
                endpoint: $"GET {path}",
                scope: scope,
                httpStatusCode: ((int)exception.StatusCode).ToString(System.Globalization.CultureInfo.InvariantCulture),
                errorBody: exception.ResponseBody,
                tokenExists: HasAccessToken,
                currentUserId: _session?.Auth.CurrentUserId,
                currentRole: _session?.Auth.CurrentUserRole,
                probableLayer: ResolveDrawingListErrorLayer(exception.StatusCode));
            throw new InvalidOperationException(ApiErrorMessageMapper.ToUserMessage(DrawingApiOperation.List, exception), exception);
        }

        DrawingSummaryParseResult parseResult = DrawingApiResultMapper.ToDrawingSummaryParseResult(response.Body);
        RenderDiagnosticsLogger.LogDrawingListFetchTrace(
            apiMode: "real-api",
            baseUrl: _apiClient.BaseUrl,
            endpoint: $"GET {path}",
            scope: scope,
            queryParameters: string.IsNullOrWhiteSpace(scope) ? "none" : $"scope={scope.Trim()}",
            httpStatusCode: ((int)response.StatusCode).ToString(System.Globalization.CultureInfo.InvariantCulture),
            wrapperPathDetected: parseResult.WrapperPath,
            rawItemCount: parseResult.RawItemCount,
            mappedItemCount: parseResult.Items.Count,
            currentUserId: _session?.Auth.CurrentUserId,
            currentRole: _session?.Auth.CurrentUserRole,
            tokenExists: !string.IsNullOrWhiteSpace(_authTokenProvider?.AccessToken));

        return parseResult.Items;
    }

    public async Task<AnalysisResult> GetAnalysisResultAsync(
        string drawingId,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);

        string resultJson = await ExecuteAsync(
            DrawingApiOperation.Result,
            () =>
            {
                // ?filter=true 는 BE 가 10-class 화이트리스트 + BFS 재배선을 적용한
                // 결과를 돌려준다. 합성 edge (RE_NNNN) 의 polyline 이 실제 도면 위
                // 파이프 경로와 어긋나 보일 수 있어 기본은 raw 응답 사용 — 모든
                // 심볼/edge 와 원본 좌표가 보존된다. (파일 다운로드는 raw/download.)
                string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/result";
                RenderDiagnosticsLogger.LogDrawingIdTrace(
                    nameof(AnalysisApiService),
                    "result-request",
                    ("drawing_id", drawingId));
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "GET",
                    path,
                    "result-fetch");
                return _apiClient.GetAsync<string>(
                    path,
                    cancellationToken);
            });

        return DrawingApiResultMapper.ToAnalysisResult(drawingId, resultJson);
    }

    public Task<string> GetRawAnalysisResultJsonAsync(
        string drawingId,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);

        RenderDiagnosticsLogger.LogDrawingIdTrace(
            nameof(AnalysisApiService),
            "result-raw-download-request",
            ("drawing_id", drawingId));

        return ExecuteAsync(
            DrawingApiOperation.Result,
            () =>
            {
                // /result/download 은 BE 가 10-class 화이트리스트 + BFS 재배선을 적용한
                // 결과를 돌려준다 — 합성 edge (RE_NNNN) 의 polyline 이 실제 도면 위
                // 파이프 경로와 어긋나 보일 수 있음. raw/download 는 엔진 원본 그대로라
                // 모든 심볼/edge 와 원본 좌표가 그대로 보존되어 시각화가 정확.
                string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/result/raw/download";
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "GET",
                    path,
                    "result-raw-download");
                return _apiClient.GetAsync<string>(
                    path,
                    cancellationToken);
            });
    }

    public async Task<string> UpdateDrawingTitleAsync(
        string drawingId,
        string title,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        ArgumentException.ThrowIfNullOrWhiteSpace(title);

        string trimmedTitle = title.Trim();
        DrawingUpdateResponseDto response = await ExecuteAsync(
            DrawingApiOperation.Detail,
            () =>
            {
                string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}";
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "PATCH",
                    path,
                    "drawing-title-update",
                    drawingId,
                    tokenExists: HasAccessToken);
                return _apiClient.PatchJsonAsync<DrawingUpdateRequestDto, DrawingUpdateResponseDto>(
                    path,
                    new DrawingUpdateRequestDto(trimmedTitle),
                    cancellationToken);
            });

        return ResolveUpdatedTitle(response) ?? trimmedTitle;
    }

    public Task<DrawingSummaryDto> GetDrawingAsync(string drawingId, CancellationToken cancellationToken)
    {
        return ExecuteAsync(
            DrawingApiOperation.Detail,
            () =>
            {
                string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}";
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "GET",
                    path,
                    "drawing-detail");
                return _apiClient.GetAsync<DrawingSummaryDto>(
                    path,
                    cancellationToken);
            });
    }

    private static string ResolveRequestedDrawingTitle(string? drawingTitle, string originalFileName)
    {
        string? title = FirstNotEmpty(
            drawingTitle,
            Path.GetFileNameWithoutExtension(originalFileName),
            originalFileName);

        return title?.Trim() ?? originalFileName.Trim();
    }

    private static string? ResolveUpdatedTitle(DrawingUpdateResponseDto response)
    {
        string? direct = FirstNotEmpty(
            response.Title,
            response.Name,
            response.OriginalFilename,
            response.OriginalFilenameSnake,
            FindString(response.Extra, "title", "name", "originalFilename", "original_filename"));

        if (!string.IsNullOrWhiteSpace(direct))
        {
            return Path.GetFileNameWithoutExtension(direct.Trim());
        }

        JsonElement? data = response.Data;
        if (data is { ValueKind: JsonValueKind.Object })
        {
            string? fromData = FindString(data.Value, "title", "name", "originalFilename", "original_filename");
            if (!string.IsNullOrWhiteSpace(fromData))
            {
                return Path.GetFileNameWithoutExtension(fromData.Trim());
            }
        }

        return null;
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        foreach (string? value in values)
        {
            if (!string.IsNullOrWhiteSpace(value))
            {
                return value;
            }
        }

        return null;
    }

    private static string? FindString(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        if (extra is null)
        {
            return null;
        }

        foreach (string name in names)
        {
            if (extra.TryGetValue(name, out JsonElement value) && value.ValueKind == JsonValueKind.String)
            {
                return value.GetString();
            }
        }

        return null;
    }

    private static string? FindString(JsonElement element, params string[] names)
    {
        foreach (string name in names)
        {
            if (element.TryGetProperty(name, out JsonElement value) && value.ValueKind == JsonValueKind.String)
            {
                return value.GetString();
            }
        }

        return null;
    }

    public async Task<DrawingStatusSnapshot> GetDrawingStatusAsync(string drawingId, CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);

        DrawingStatusResponseDto statusResponse = await ExecuteAsync(
            DrawingApiOperation.Status,
            () =>
            {
                string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/status";
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "GET",
                    path,
                    "dashboard-status-refresh",
                    drawingId,
                    tokenExists: HasAccessToken);
                return _apiClient.GetAsync<DrawingStatusResponseDto>(
                    path,
                    cancellationToken);
            });

        return new DrawingStatusSnapshot(
            drawingId.Trim(),
            DrawingApiResultMapper.GetStatus(statusResponse),
            DrawingApiResultMapper.GetProgress(statusResponse),
            DrawingApiResultMapper.GetProgressStep(statusResponse),
            DrawingApiResultMapper.GetProgressDetailMessage(statusResponse));
    }

    public async Task DeleteDrawingAsync(string drawingId, CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);

        string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}";
        RenderDiagnosticsLogger.LogDrawingDeleteTrace(
            drawingId,
            drawingNo: null,
            status: null,
            currentRole: _session?.Auth.CurrentUserRole,
            currentUserId: _session?.Auth.CurrentUserId,
            canDelete: "unknown-service-call",
            deleteEndpoint: $"DELETE {path}",
            httpStatus: "pending",
            errorBodyPreview: null,
            tokenExists: HasAccessToken);

        try
        {
            await _apiClient.DeleteAsync(path, cancellationToken);
            RenderDiagnosticsLogger.LogDrawingDeleteTrace(
                drawingId,
                drawingNo: null,
                status: null,
                currentRole: _session?.Auth.CurrentUserRole,
                currentUserId: _session?.Auth.CurrentUserId,
                canDelete: "unknown-service-call",
                deleteEndpoint: $"DELETE {path}",
                httpStatus: "success",
                errorBodyPreview: null,
                tokenExists: HasAccessToken);
        }
        catch (ApiException exception)
        {
            RenderDiagnosticsLogger.LogDrawingDeleteTrace(
                drawingId,
                drawingNo: null,
                status: null,
                currentRole: _session?.Auth.CurrentUserRole,
                currentUserId: _session?.Auth.CurrentUserId,
                canDelete: "unknown-service-call",
                deleteEndpoint: $"DELETE {path}",
                httpStatus: ((int)exception.StatusCode).ToString(System.Globalization.CultureInfo.InvariantCulture),
                errorBodyPreview: exception.ResponseBody,
                tokenExists: HasAccessToken);
            throw new InvalidOperationException(ApiErrorMessageMapper.ToUserMessage(DrawingApiOperation.Delete, exception), exception);
        }
    }

    public Task CancelAnalysisAsync(string drawingId, CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);

        return ExecuteAsync(
            DrawingApiOperation.Cancel,
            () =>
            {
                string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/cancel";
                RenderDiagnosticsLogger.LogEndpointCallTrace(
                    nameof(AnalysisApiService),
                    "POST",
                    path,
                    "cancel-analysis",
                    drawingId,
                    tokenExists: HasAccessToken);
                return _apiClient.PostAsync<string>(path, cancellationToken);
            });
    }

    private async Task PollUntilCompletedAsync(
        string drawingId,
        Action<AnalysisProgressUpdate> progressCallback,
        CancellationToken cancellationToken,
        bool requestRun = false)
    {
        int consecutiveUnknownStatusAttempts = 0;
        int lastDisplayProgress = 0;
        bool hasReliableRunningProgress = false;

        for (int attempt = 1; attempt <= _maxPollingAttempts; attempt++)
        {
            RenderDiagnosticsLogger.LogDrawingIdTrace(
                nameof(AnalysisApiService),
                "status-request",
                ("drawing_id", drawingId),
                ("attempt", attempt.ToString(System.Globalization.CultureInfo.InvariantCulture)));

            DrawingStatusResponseDto statusResponse = await ExecuteAsync(
                DrawingApiOperation.Status,
                () =>
                {
                    string path = $"{DrawingsPath}/{Uri.EscapeDataString(drawingId)}/status";
                    RenderDiagnosticsLogger.LogEndpointCallTrace(
                        nameof(AnalysisApiService),
                        "GET",
                        path,
                        "status-poll",
                        drawingId,
                        tokenExists: HasAccessToken);
                    return _apiClient.GetAsync<DrawingStatusResponseDto>(
                        path,
                        cancellationToken);
                });

            string status = DrawingApiResultMapper.GetStatus(statusResponse);
            AnalysisStatusState state = ParseStatus(status);
            int? apiProgress = DrawingApiResultMapper.GetProgress(statusResponse);
            string? progressStep = DrawingApiResultMapper.GetProgressStep(statusResponse);
            if (state == AnalysisStatusState.Completed
                && string.Equals(progressStep, AnalysisProgressStepMapper.Completed, StringComparison.OrdinalIgnoreCase))
            {
                progressStep = AnalysisProgressStepMapper.ResultReady;
            }
            string? progressMessage = DrawingApiResultMapper.GetProgressDetailMessage(statusResponse);
            AnalysisProgressStage stage = AnalysisProgressStepMapper.ResolveStage(progressStep, ResolveStage(state));
            int progress = ResolveProgress(
                state,
                apiProgress,
                lastDisplayProgress,
                hasReliableRunningProgress);
            bool isIndeterminate = !apiProgress.HasValue && state is not AnalysisStatusState.Completed;
            consecutiveUnknownStatusAttempts = state == AnalysisStatusState.Unknown
                ? consecutiveUnknownStatusAttempts + 1
                : 0;

            if (state is AnalysisStatusState.Pending or AnalysisStatusState.Running)
            {
                int normalizedApiProgress = apiProgress.HasValue
                    ? DrawingProgressNormalizer.Normalize(apiProgress.Value)
                    : 0;
                if (normalizedApiProgress > 0
                    && normalizedApiProgress < DrawingProgressNormalizer.CompletedDisplayMaxProgress)
                {
                    hasReliableRunningProgress = true;
                }

                lastDisplayProgress = progress;
            }

            progressCallback(new AnalysisProgressUpdate(
                stage,
                progress,
                ResolveStatusMessage(state, consecutiveUnknownStatusAttempts, progressMessage),
                isIndeterminate,
                progressStep: progressStep));

            RenderDiagnosticsLogger.LogAnalysisPollingTrace(
                "polling-start",
                drawingId,
                status,
                apiProgress,
                progress,
                stage.ToString(),
                requestRun: requestRun);

            if (consecutiveUnknownStatusAttempts >= MaxConsecutiveUnknownStatusAttempts)
            {
                string displayStatus = string.IsNullOrWhiteSpace(status) ? "empty" : status;
                throw new InvalidOperationException(
                    $"분석 상태를 확인할 수 없습니다. 서버 상태값 '{displayStatus}'이 반복해서 반환되었습니다. 잠시 후 다시 시도해 주세요.");
            }

            if (state == AnalysisStatusState.Completed)
            {
                return;
            }

            if (state == AnalysisStatusState.Failed)
            {
                string message = DrawingApiResultMapper.GetStatusMessage(statusResponse)
                    ?? "분석 처리 중 오류가 발생했습니다.";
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

    private static string ResolveDrawingListErrorLayer(System.Net.HttpStatusCode statusCode)
    {
        int code = (int)statusCode;
        if (statusCode is System.Net.HttpStatusCode.Unauthorized or System.Net.HttpStatusCode.Forbidden)
        {
            return "auth";
        }

        if (statusCode == System.Net.HttpStatusCode.BadRequest || code == 422)
        {
            return "FE request";
        }

        if (code >= 500)
        {
            return "BE server";
        }

        return "unknown";
    }

    private static DrawingRunRequestDto CreateRunRequest(string inputFormatOrExtension, string? analysisModelKey = null)
    {
        string pipelineRoute = NormalizeInputFormat(inputFormatOrExtension);
        if (string.IsNullOrWhiteSpace(pipelineRoute))
        {
            throw new ArgumentException("Drawing input format is required to choose an analysis engine.", nameof(inputFormatOrExtension));
        }

        return new DrawingRunRequestDto(
            pipelineRoute,
            ResolveEngine(pipelineRoute, analysisModelKey));
    }

    private static string NormalizeInputFormat(string? inputFormatOrExtension)
    {
        if (string.IsNullOrWhiteSpace(inputFormatOrExtension))
        {
            return string.Empty;
        }

        return inputFormatOrExtension.Trim().TrimStart('.').ToLowerInvariant();
    }

    private static string ResolveEngine(string pipelineRoute, string? analysisModelKey = null)
    {
        string? requestedModelKey = NormalizeAnalysisModelKey(analysisModelKey);

        if (!string.IsNullOrWhiteSpace(requestedModelKey) && IsEngineSupportedForInput(requestedModelKey!, pipelineRoute))
        {
            return requestedModelKey!;
        }

        return pipelineRoute switch
        {
            "dwg" or "dxf" => PrecisionAnalysisModelKey,
            _ => OmniAnalysisModelKey
        };
    }

    private static bool IsEngineSupportedForInput(string engine, string pipelineRoute)
    {
        bool isVector = string.Equals(pipelineRoute, "dwg", StringComparison.OrdinalIgnoreCase)
            || string.Equals(pipelineRoute, "dxf", StringComparison.OrdinalIgnoreCase);
        return engine switch
        {
            PrecisionAnalysisModelKey or BaselineAnalysisModelKey or StrictAnalysisModelKey or RobustAnalysisModelKey => isVector,
            OmniAnalysisModelKey => true,
            _ => false
        };
    }

    private static string? NormalizeAnalysisModelKey(string? analysisModelKey)
    {
        if (string.IsNullOrWhiteSpace(analysisModelKey))
        {
            return null;
        }

        string normalized = analysisModelKey.Trim().ToLowerInvariant();
        return normalized == DefaultAnalysisModelKey
            ? null
            : normalized;
    }

    private static AnalysisStatusState ParseStatus(string status)
    {
        return DrawingStatusMapper.Parse(status) switch
        {
            DrawingStatus.Uploaded => AnalysisStatusState.Pending,
            DrawingStatus.Processing => AnalysisStatusState.Running,
            DrawingStatus.Completed => AnalysisStatusState.Completed,
            DrawingStatus.Failed => AnalysisStatusState.Failed,
            _ => AnalysisStatusState.Unknown
        };
    }

    private static AnalysisProgressStage ResolveStage(AnalysisStatusState state)
    {
        return state switch
        {
            AnalysisStatusState.Pending => AnalysisProgressStage.Preparing,
            AnalysisStatusState.Running => AnalysisProgressStage.Analyzing,
            AnalysisStatusState.Completed => AnalysisProgressStage.LoadingResult,
            AnalysisStatusState.Failed => AnalysisProgressStage.Failed,
            _ => AnalysisProgressStage.Unknown
        };
    }

    private static int ResolveProgress(
        AnalysisStatusState state,
        int? apiProgress,
        int currentDisplayProgress = 0,
        bool hasReliableRunningProgress = false)
    {
        if (apiProgress.HasValue)
        {
            int normalizedApiProgress = DrawingProgressNormalizer.Normalize(apiProgress.Value);
            if (state is AnalysisStatusState.Pending or AnalysisStatusState.Running
                && normalizedApiProgress >= DrawingProgressNormalizer.CompletedDisplayMaxProgress
                && !hasReliableRunningProgress
                && currentDisplayProgress <= 0)
            {
                return 0;
            }

            int displayProgress = DrawingProgressNormalizer.NormalizeDisplayProgress(
                ToApiStatusValue(state),
                apiProgress.Value,
                completedMaxProgress: StatusCompletedProgress,
                incompleteMaxProgress: LoadingResultProgress);

            return state is AnalysisStatusState.Pending or AnalysisStatusState.Running
                ? Math.Max(currentDisplayProgress, displayProgress)
                : displayProgress;
        }

        return state switch
        {
            AnalysisStatusState.Pending => 0,
            AnalysisStatusState.Running => 0,
            AnalysisStatusState.Completed => StatusCompletedProgress,
            AnalysisStatusState.Failed => FailedProgress,
            _ => 0
        };
    }

    private static string ToApiStatusValue(AnalysisStatusState state)
    {
        return state switch
        {
            AnalysisStatusState.Pending => DrawingStatusMapper.ToApiValue(DrawingStatus.Uploaded),
            AnalysisStatusState.Running => DrawingStatusMapper.ToApiValue(DrawingStatus.Processing),
            AnalysisStatusState.Completed => DrawingStatusMapper.ToApiValue(DrawingStatus.Completed),
            AnalysisStatusState.Failed => DrawingStatusMapper.ToApiValue(DrawingStatus.Failed),
            _ => string.Empty
        };
    }

    private static string ResolveStatusMessage(
        AnalysisStatusState state,
        int unknownAttemptCount = 0,
        string? progressDetailMessage = null)
    {
        if (state == AnalysisStatusState.Unknown && unknownAttemptCount > 0)
        {
            return $"서버의 분석 상태를 해석하는 중입니다. ({unknownAttemptCount}/{MaxConsecutiveUnknownStatusAttempts})";
        }

        if (!string.IsNullOrWhiteSpace(progressDetailMessage)
            && state is AnalysisStatusState.Pending or AnalysisStatusState.Running or AnalysisStatusState.Completed)
        {
            return progressDetailMessage.Trim();
        }

        return state switch
        {
            AnalysisStatusState.Pending => "AI가 도면을 분석할 준비를 하는 중입니다...",
            AnalysisStatusState.Running => "AI가 도면을 분석하는 중입니다...",
            AnalysisStatusState.Completed => "분석 결과를 정리하는 중입니다...",
            AnalysisStatusState.Failed => "분석 처리 중 오류가 발생했습니다.",
            _ => "분석 진행 상태를 확인하는 중입니다..."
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
