using System;

namespace frontend.Models;

public class SaveResult
{
    public bool IsSuccess { get; init; }

    public string Message { get; init; } = string.Empty;

    public DateTimeOffset? SavedAt { get; init; }

    public string? StorageReference { get; init; }
}
