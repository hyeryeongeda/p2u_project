using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Analysis;

public interface IAnalysisService
{
    Task<AnalysisResult> AnalyzeAsync(
        DrawingFile drawingFile,
        Action<int, string> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken);
}
