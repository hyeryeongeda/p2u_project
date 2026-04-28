using System;

namespace frontend.Services.Analysis;

public sealed class AnalysisProgressUpdate
{
    public AnalysisProgressUpdate(int progress, string message, bool isIndeterminate)
    {
        Progress = Math.Clamp(progress, 0, 100);
        Message = string.IsNullOrWhiteSpace(message)
            ? "분석 진행 상태를 확인하는 중입니다..."
            : message;
        IsIndeterminate = isIndeterminate;
    }

    public int Progress { get; }

    public string Message { get; }

    public bool IsIndeterminate { get; }
}
