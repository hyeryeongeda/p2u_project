using System;
using System.Globalization;
using System.Text.Json;
using frontend.Models;

namespace frontend.Services.Analysis;

public static class DrawingProgressNormalizer
{
    public const int IncompleteDisplayMaxProgress = 90;
    public const int CompletedDisplayMaxProgress = 100;

    public static int? Normalize(JsonElement? value)
    {
        if (value is null)
        {
            return null;
        }

        return Normalize(value.Value);
    }

    public static int? Normalize(JsonElement value)
    {
        return value.ValueKind switch
        {
            JsonValueKind.Number => value.TryGetDouble(out double number) ? Normalize(number) : null,
            JsonValueKind.String => Normalize(value.GetString()),
            _ => null
        };
    }

    public static int? Normalize(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        return double.TryParse(value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out double number)
            ? Normalize(number)
            : null;
    }

    public static int NormalizeOrDefault(JsonElement? value, int fallback = 0)
    {
        return Normalize(value) ?? fallback;
    }

    public static int NormalizeOrDefault(double? value, int fallback = 0)
    {
        return value.HasValue ? Normalize(value.Value) : fallback;
    }

    public static int Normalize(double value)
    {
        if (double.IsNaN(value) || double.IsInfinity(value))
        {
            return 0;
        }

        double percent = value > 0d && value <= 1d
            ? value * 100d
            : value;

        return Math.Clamp((int)Math.Round(percent, MidpointRounding.AwayFromZero), 0, 100);
    }

    public static int NormalizeDisplayProgress(
        string? status,
        int? progress,
        int fallback = 0,
        int completedMaxProgress = CompletedDisplayMaxProgress,
        int incompleteMaxProgress = IncompleteDisplayMaxProgress)
    {
        DrawingStatus drawingStatus = DrawingStatusMapper.Parse(status);

        if (drawingStatus == DrawingStatus.Completed)
        {
            int completedProgress = progress.HasValue
                ? Normalize(progress.Value)
                : completedMaxProgress;
            return Math.Clamp(completedProgress, 0, completedMaxProgress);
        }

        if (drawingStatus is DrawingStatus.Failed or DrawingStatus.Cancelled)
        {
            return 0;
        }

        if (!progress.HasValue)
        {
            return 0;
        }

        int normalized = Normalize(progress.Value);
        if (normalized >= CompletedDisplayMaxProgress)
        {
            return Math.Clamp(incompleteMaxProgress, 0, CompletedDisplayMaxProgress);
        }

        return Math.Clamp(normalized, 0, CompletedDisplayMaxProgress);
    }

    public static int PreserveNonDecreasingProgress(
        AnalysisProgressStage stage,
        int currentProgress,
        int nextProgress)
    {
        int current = Normalize(currentProgress);
        int next = Normalize(nextProgress);

        if (stage is AnalysisProgressStage.Completed or AnalysisProgressStage.Failed)
        {
            return next;
        }

        return Math.Max(current, next);
    }

    public static int PreserveNonDecreasingProgress(
        string? status,
        int currentProgress,
        int nextProgress)
    {
        DrawingStatus drawingStatus = DrawingStatusMapper.Parse(status);
        int current = Normalize(currentProgress);
        int next = Normalize(nextProgress);

        return drawingStatus == DrawingStatus.Processing
            ? Math.Max(current, next)
            : next;
    }
}
