using System;

namespace frontend.Models;

public sealed class DrawingAccessGrantItem
{
    public string Id { get; init; } = string.Empty;

    public string DrawingId { get; init; } = string.Empty;

    public string GranteeUserId { get; init; } = string.Empty;

    public string GranteeName { get; init; } = string.Empty;

    public string GranteeDisplayName { get; init; } = string.Empty;

    public string GranteeEmail { get; init; } = string.Empty;

    public string GranteeDepartmentId { get; init; } = string.Empty;

    public string GranteeDepartmentName { get; init; } = string.Empty;

    public string GranteeRole { get; init; } = string.Empty;

    public string GranteePosition { get; init; } = string.Empty;

    public string RequestedBy { get; init; } = string.Empty;

    public string RequestedByName { get; init; } = string.Empty;

    public string ApproverUserId { get; init; } = string.Empty;

    public string Status { get; init; } = string.Empty;

    public string Scope { get; init; } = string.Empty;

    public string LcaDepartmentId { get; init; } = string.Empty;

    public DateTime? ExpiresAt { get; init; }

    public DateTime? ApprovedAt { get; init; }

    public DateTime? RejectedAt { get; init; }

    public DateTime? RevokedAt { get; init; }

    public string RejectionReason { get; init; } = string.Empty;

    public DateTime CreatedAt { get; init; }

    public bool CanRevoke => string.Equals(Status, "APPROVED", StringComparison.OrdinalIgnoreCase);

    public bool CanApproveOrReject =>
        string.Equals(Status, "PENDING_LEAD", StringComparison.OrdinalIgnoreCase)
        || string.Equals(Status, "PENDING_CHIEF", StringComparison.OrdinalIgnoreCase);
}
