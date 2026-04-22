using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Analysis;

public class MockAnalysisService : IAnalysisService
{
    public async Task<AnalysisResult> AnalyzeAsync(
        DrawingFile drawingFile,
        Action<int, string> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        ArgumentNullException.ThrowIfNull(progressCallback);

        (int Progress, string Message)[] steps =
        [
            (0, "Validating the uploaded drawing file."),
            (30, "Extracting symbols and labels."),
            (60, "Resolving connections and scene layout."),
            (100, "Preparing the automatic renderer output.")
        ];

        foreach ((int progress, string message) in steps)
        {
            cancellationToken.ThrowIfCancellationRequested();
            progressCallback(progress, message);
            await Task.Delay(progress == 100 ? 300 : 700, cancellationToken);

            if (simulateFailure && progress == 60)
            {
                throw new InvalidOperationException("The mock analysis service failed while preparing the automatic renderer result.");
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
