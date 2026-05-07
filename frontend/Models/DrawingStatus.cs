using System;

namespace frontend.Models;

public enum DrawingStatus
{
    Unknown,
    Uploaded,
    Processing,
    Completed,
    Failed
}

public static class DrawingStatusMapper
{
    public const string UploadedValue = "UPLOADED";
    public const string ProcessingValue = "PROCESSING";
    public const string CompletedValue = "COMPLETED";
    public const string FailedValue = "FAILED";

    public static DrawingStatus Parse(string? value)
    {
        string normalized = NormalizeKey(value);

        return normalized switch
        {
            "UPLOADED" or "QUEUED" or "PENDING" or "WAITING" or "CREATED" or "READY" => DrawingStatus.Uploaded,
            "PROCESSING" or "RUNNING" or "ANALYZING" or "INPROGRESS" or "STARTED" => DrawingStatus.Processing,
            "COMPLETED" or "COMPLETE" or "DONE" or "SUCCESS" or "SUCCEEDED" or "FINISHED" => DrawingStatus.Completed,
            "FAILED" or "FAIL" or "ERROR" or "ERRORED" or "CANCELED" or "CANCELLED" => DrawingStatus.Failed,
            _ => DrawingStatus.Unknown
        };
    }

    public static string ToApiValue(DrawingStatus status)
    {
        return status switch
        {
            DrawingStatus.Uploaded => UploadedValue,
            DrawingStatus.Processing => ProcessingValue,
            DrawingStatus.Completed => CompletedValue,
            DrawingStatus.Failed => FailedValue,
            _ => string.Empty
        };
    }

    public static string NormalizeStatusValue(string? value)
    {
        DrawingStatus status = Parse(value);
        return status == DrawingStatus.Unknown
            ? (value ?? string.Empty).Trim()
            : ToApiValue(status);
    }

    public static bool IsUploaded(string? value) => Parse(value) == DrawingStatus.Uploaded;

    public static bool IsProcessing(string? value) => Parse(value) == DrawingStatus.Processing;

    public static bool IsCompleted(string? value) => Parse(value) == DrawingStatus.Completed;

    public static bool IsFailed(string? value) => Parse(value) == DrawingStatus.Failed;

    private static string NormalizeKey(string? value)
    {
        return (value ?? string.Empty)
            .Trim()
            .Replace("_", string.Empty, StringComparison.Ordinal)
            .Replace("-", string.Empty, StringComparison.Ordinal)
            .Replace(" ", string.Empty, StringComparison.Ordinal)
            .ToUpperInvariant();
    }
}
