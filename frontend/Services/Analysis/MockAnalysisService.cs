using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Analysis;

public class MockAnalysisService : IAnalysisService
{
    public async Task<AnalysisResult> AnalyzeAsync(
        DrawingFile drawingFile,
        Action<AnalysisProgressUpdate> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        ArgumentNullException.ThrowIfNull(progressCallback);

        AnalysisProgressUpdate[] steps =
        [
            new(0, "도면 파일을 업로드하는 중입니다...", true),
            new(10, "분석을 요청하는 중입니다...", true),
            new(55, "AI가 도면을 분석하는 중입니다...", true),
            new(90, "분석 결과를 불러오는 중입니다...", true),
            new(100, "분석이 완료되었습니다.", false)
        ];

        foreach (AnalysisProgressUpdate step in steps)
        {
            cancellationToken.ThrowIfCancellationRequested();
            progressCallback(step);
            await Task.Delay(step.Progress == 100 ? 300 : 700, cancellationToken);

            if (simulateFailure && step.Progress == 55)
            {
                throw new InvalidOperationException("모의 분석 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.");
            }
        }

        return CreateMockResult(drawingFile);
    }

    public static AnalysisResult CreateMockResult(DrawingFile drawingFile, string? requestedSceneName = null)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        return MockAnalysisSceneLoader.Load(drawingFile, requestedSceneName);
    }
}
