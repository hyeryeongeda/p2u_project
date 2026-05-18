namespace frontend.Services.Drawings;

public sealed record DrawingStatusSnapshot(
    string DrawingId,
    string Status,
    int? Progress,
    string? ProgressStep,
    string? ProgressMessage);
