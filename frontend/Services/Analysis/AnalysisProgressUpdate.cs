using System;

namespace frontend.Services.Analysis;

public enum AnalysisProgressStage
{
    Unknown,
    Preparing,
    Uploading,
    RequestingAnalysis,
    Analyzing,
    LoadingResult,
    Completed,
    Failed
}

public enum AnalysisCancellationReason
{
    None,
    UserRequest,
    UserNavigation,
    Retry,
    Dispose,
    Timeout
}

public sealed class AnalysisProgressUpdate
{
    public AnalysisProgressUpdate(
        AnalysisProgressStage stage,
        int progress,
        string message,
        bool isIndeterminate)
    {
        Stage = stage;
        Progress = Math.Clamp(progress, 0, 100);
        Message = string.IsNullOrWhiteSpace(message)
            ? "분석 진행 상태를 확인하는 중입니다..."
            : message;
        IsIndeterminate = isIndeterminate;
    }

    public AnalysisProgressStage Stage { get; }

    public int Progress { get; }

    public string Message { get; }

    public bool IsIndeterminate { get; }
}
