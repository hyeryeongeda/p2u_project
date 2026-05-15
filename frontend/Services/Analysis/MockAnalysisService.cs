using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Analysis;

public class MockAnalysisService : IAnalysisService
{
    private const int UploadingProgress = 0;
    private const int RequestingAnalysisProgress = 10;
    private const int AnalyzingProgress = 55;
    private const int LoadingResultProgress = 90;
    private const int CompletedProgress = 100;
    private const int IntermediateStepDelayMilliseconds = 700;
    private const int FinalStepDelayMilliseconds = 300;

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

        AnalysisProgressUpdate[] steps =
        [
            new(AnalysisProgressStage.Uploading, UploadingProgress, "도면 파일을 업로드하는 중입니다...", true),
            new(AnalysisProgressStage.RequestingAnalysis, RequestingAnalysisProgress, "분석을 요청하는 중입니다...", true),
            new(AnalysisProgressStage.Analyzing, AnalyzingProgress, "AI가 도면을 분석하는 중입니다...", true),
            new(AnalysisProgressStage.LoadingResult, LoadingResultProgress, "분석 결과를 불러오는 중입니다...", true),
            new(AnalysisProgressStage.Completed, CompletedProgress, "분석이 완료되었습니다.", false)
        ];

        foreach (AnalysisProgressUpdate step in steps)
        {
            cancellationToken.ThrowIfCancellationRequested();
            progressCallback(step);

            int delayMilliseconds = step.Stage == AnalysisProgressStage.Completed
                ? FinalStepDelayMilliseconds
                : IntermediateStepDelayMilliseconds;

            await Task.Delay(delayMilliseconds, cancellationToken);

            if (simulateFailure && step.Stage == AnalysisProgressStage.Analyzing)
            {
                throw new InvalidOperationException("모의 분석 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.");
            }
        }

        return CreateMockResult(drawingFile);
    }

    public async Task<AnalysisResult> ResumeAnalysisAsync(
        string drawingId,
        Action<AnalysisProgressUpdate> progressCallback,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        ArgumentNullException.ThrowIfNull(progressCallback);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.Analyzing,
            AnalyzingProgress,
            "기존 mock 도면의 분석 상태를 확인하는 중입니다...",
            true));
        await Task.Delay(IntermediateStepDelayMilliseconds, cancellationToken);

        progressCallback(new AnalysisProgressUpdate(
            AnalysisProgressStage.Completed,
            CompletedProgress,
            "분석이 완료되었습니다.",
            false));

        return CreateMockResult(new DrawingFile
        {
            FileName = $"{drawingId}.dwg",
            FilePath = drawingId,
            Extension = ".dwg",
            FileSizeBytes = 0
        });
    }

    public Task<AnalysisResult> RunExistingAnalysisAsync(
        string drawingId,
        string inputFormat,
        Action<AnalysisProgressUpdate> progressCallback,
        CancellationToken cancellationToken,
        string? analysisModelKey = null)
    {
        return ResumeAnalysisAsync(drawingId, progressCallback, cancellationToken);
    }

    public Task<AnalysisResult> OpenExistingDrawingAsync(
        string drawingId,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        return Task.FromResult(CreateMockResult(new DrawingFile
        {
            FileName = $"{drawingId}.dwg",
            FilePath = drawingId,
            Extension = ".dwg",
            FileSizeBytes = 0
        }));
    }

    public Task DeleteDrawingAsync(
        string drawingId,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        return Task.CompletedTask;
    }

    public Task CancelAnalysisAsync(
        string drawingId,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        return Task.CompletedTask;
    }

    public static AnalysisResult CreateMockResult(DrawingFile drawingFile, string? requestedSceneName = null)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        return MockAnalysisSceneLoader.Load(drawingFile, requestedSceneName);
    }
}
