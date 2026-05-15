using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Analysis;

public interface IAnalysisService
{
    Task<AnalysisResult> AnalyzeAsync(
        DrawingFile drawingFile,
        Action<AnalysisProgressUpdate> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken,
        string? analysisModelKey = null,
        string? drawingTitle = null);

    Task<AnalysisResult> UploadAndAnalyzeAsync(
        DrawingFile drawingFile,
        Action<AnalysisProgressUpdate> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken,
        string? analysisModelKey = null,
        string? drawingTitle = null);

    Task<AnalysisResult> ResumeAnalysisAsync(
        string drawingId,
        Action<AnalysisProgressUpdate> progressCallback,
        CancellationToken cancellationToken);

    Task<AnalysisResult> RunExistingAnalysisAsync(
        string drawingId,
        string inputFormat,
        Action<AnalysisProgressUpdate> progressCallback,
        CancellationToken cancellationToken,
        string? analysisModelKey = null);

    Task<AnalysisResult> OpenExistingDrawingAsync(
        string drawingId,
        CancellationToken cancellationToken);

    Task DeleteDrawingAsync(
        string drawingId,
        CancellationToken cancellationToken);

    Task CancelAnalysisAsync(
        string drawingId,
        CancellationToken cancellationToken);
}
