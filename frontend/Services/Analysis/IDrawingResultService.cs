using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Analysis;

public interface IDrawingResultService
{
    Task<AnalysisResult> GetAnalysisResultAsync(
        string drawingId,
        CancellationToken cancellationToken = default);

    Task<string> GetRawAnalysisResultJsonAsync(
        string drawingId,
        CancellationToken cancellationToken = default);

    Task<string> UpdateDrawingTitleAsync(
        string drawingId,
        string title,
        CancellationToken cancellationToken = default);
}
