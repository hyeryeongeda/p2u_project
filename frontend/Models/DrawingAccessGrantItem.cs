using System;

namespace frontend.Models;

public sealed class DrawingAccessGrantItem
{
    public string Id { get; init; } = string.Empty;

    public string DrawingId { get; init; } = string.Empty;

    public string GranteeUserId { get; init; } = string.Empty;

    public string Status { get; init; } = string.Empty;

    public string Scope { get; init; } = string.Empty;

    public DateTime? ExpiresAt { get; init; }

    public DateTime CreatedAt { get; init; }

    public bool CanRevoke => string.Equals(Status, "APPROVED", StringComparison.OrdinalIgnoreCase);
}
