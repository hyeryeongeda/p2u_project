using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Drawings;

public sealed class MockDrawingAccessGrantService : IDrawingAccessGrantService
{
    private static readonly DrawingAccessGrantItem[] s_seed =
    {
        new()
        {
            Id = "mock-grant-001",
            DrawingId = "DR-2026-002",
            GranteeUserId = "mock-user-fe-001",
            GranteeName = "FE 공유 사용자",
            GranteeEmail = "fe.shared@example.com",
            GranteeDepartmentName = "FE팀",
            RequestedBy = "mock-owner-001",
            Status = "APPROVED",
            Scope = "INTRA_TEAM",
            ExpiresAt = new DateTime(2026, 5, 20),
            ApprovedAt = new DateTime(2026, 5, 1),
            CreatedAt = new DateTime(2026, 5, 1)
        },
        new()
        {
            Id = "mock-grant-002",
            DrawingId = "DR-2026-004",
            GranteeUserId = "mock-user-qa-001",
            GranteeName = "QA 검토자",
            GranteeEmail = "qa.reviewer@example.com",
            GranteeDepartmentName = "QA팀",
            RequestedBy = "mock-owner-002",
            Status = "PENDING_CHIEF",
            Scope = "CROSS_TEAM",
            ExpiresAt = null,
            CreatedAt = new DateTime(2026, 5, 2)
        }
    };

    private readonly List<DrawingAccessGrantItem> _items = s_seed.ToList();

    public bool SupportsMutations => true;

    public Task<IReadOnlyList<DrawingAccessGrantItem>> GetDrawingGrantsAsync(
        string drawingId,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();

        IReadOnlyList<DrawingAccessGrantItem> items = _items
            .Where(item => string.Equals(item.DrawingId, drawingId, StringComparison.OrdinalIgnoreCase))
            .ToArray();

        return Task.FromResult(items);
    }

    public Task<IReadOnlyList<DrawingAccessGrantItem>> GetIncomingGrantRequestsAsync(
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();

        IReadOnlyList<DrawingAccessGrantItem> items = _items
            .Where(item => item.CanApproveOrReject)
            .ToArray();

        return Task.FromResult(items);
    }

    public Task<IReadOnlyList<DrawingAccessGrantItem>> GetOutgoingGrantRequestsAsync(
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();

        return Task.FromResult<IReadOnlyList<DrawingAccessGrantItem>>(_items.ToArray());
    }

    public Task<IReadOnlyList<DrawingAccessGrantItem>> CreateGrantAsync(
        string drawingId,
        string granteeUserId,
        int? durationDays,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();

        DrawingAccessGrantItem item = new()
        {
            Id = $"mock-grant-{Guid.NewGuid():N}",
            DrawingId = drawingId.Trim(),
            GranteeUserId = granteeUserId.Trim(),
            RequestedBy = "mock-current-user",
            Status = "PENDING_LEAD",
            Scope = "INTRA_TEAM",
            ExpiresAt = durationDays.HasValue ? DateTime.Today.AddDays(durationDays.Value) : null,
            CreatedAt = DateTime.Now
        };

        _items.Add(item);
        return Task.FromResult<IReadOnlyList<DrawingAccessGrantItem>>(new[] { item });
    }

    public Task<DrawingAccessGrantItem> ApproveGrantAsync(
        string grantId,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        DrawingAccessGrantItem item = UpdateStatus(grantId, "APPROVED", approvedAt: DateTime.Now);
        return Task.FromResult(item);
    }

    public Task<DrawingAccessGrantItem> RejectGrantAsync(
        string grantId,
        string? reason,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        DrawingAccessGrantItem item = UpdateStatus(grantId, "REJECTED", rejectedAt: DateTime.Now, rejectionReason: reason);
        return Task.FromResult(item);
    }

    public Task RevokeGrantAsync(string grantId, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        int index = _items.FindIndex(item => string.Equals(item.Id, grantId, StringComparison.OrdinalIgnoreCase));
        if (index >= 0)
        {
            DrawingAccessGrantItem current = _items[index];
            _items[index] = new DrawingAccessGrantItem
            {
                Id = current.Id,
                DrawingId = current.DrawingId,
                GranteeUserId = current.GranteeUserId,
                GranteeName = current.GranteeName,
                GranteeDisplayName = current.GranteeDisplayName,
                GranteeEmail = current.GranteeEmail,
                GranteeDepartmentId = current.GranteeDepartmentId,
                GranteeDepartmentName = current.GranteeDepartmentName,
                GranteeRole = current.GranteeRole,
                GranteePosition = current.GranteePosition,
                RequestedBy = current.RequestedBy,
                ApproverUserId = current.ApproverUserId,
                Status = "REVOKED",
                Scope = current.Scope,
                LcaDepartmentId = current.LcaDepartmentId,
                ExpiresAt = current.ExpiresAt,
                ApprovedAt = current.ApprovedAt,
                RejectedAt = current.RejectedAt,
                RevokedAt = DateTime.Now,
                RejectionReason = current.RejectionReason,
                CreatedAt = current.CreatedAt
            };
        }

        return Task.CompletedTask;
    }

    private DrawingAccessGrantItem UpdateStatus(
        string grantId,
        string status,
        DateTime? approvedAt = null,
        DateTime? rejectedAt = null,
        string? rejectionReason = null)
    {
        int index = _items.FindIndex(item => string.Equals(item.Id, grantId, StringComparison.OrdinalIgnoreCase));
        if (index < 0)
        {
            throw new InvalidOperationException("Grant request was not found.");
        }

        DrawingAccessGrantItem current = _items[index];
        DrawingAccessGrantItem updated = new()
        {
            Id = current.Id,
            DrawingId = current.DrawingId,
            GranteeUserId = current.GranteeUserId,
            GranteeName = current.GranteeName,
            GranteeDisplayName = current.GranteeDisplayName,
            GranteeEmail = current.GranteeEmail,
            GranteeDepartmentId = current.GranteeDepartmentId,
            GranteeDepartmentName = current.GranteeDepartmentName,
            GranteeRole = current.GranteeRole,
            GranteePosition = current.GranteePosition,
            RequestedBy = current.RequestedBy,
            ApproverUserId = "mock-current-user",
            Status = status,
            Scope = current.Scope,
            LcaDepartmentId = current.LcaDepartmentId,
            ExpiresAt = current.ExpiresAt,
            ApprovedAt = approvedAt ?? current.ApprovedAt,
            RejectedAt = rejectedAt ?? current.RejectedAt,
            RevokedAt = current.RevokedAt,
            RejectionReason = rejectionReason ?? current.RejectionReason,
            CreatedAt = current.CreatedAt
        };
        _items[index] = updated;
        return updated;
    }
}
