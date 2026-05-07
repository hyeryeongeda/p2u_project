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
            Status = "APPROVED",
            Scope = "INTRA_TEAM",
            ExpiresAt = new DateTime(2026, 5, 20),
            CreatedAt = new DateTime(2026, 5, 1)
        },
        new()
        {
            Id = "mock-grant-002",
            DrawingId = "DR-2026-004",
            GranteeUserId = "mock-user-qa-001",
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

    public Task<DrawingAccessGrantItem> CreateGrantAsync(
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
            Status = "PENDING_LEAD",
            Scope = "INTRA_TEAM",
            ExpiresAt = durationDays.HasValue ? DateTime.Today.AddDays(durationDays.Value) : null,
            CreatedAt = DateTime.Now
        };

        _items.Add(item);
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
                Status = "REVOKED",
                Scope = current.Scope,
                ExpiresAt = current.ExpiresAt,
                CreatedAt = current.CreatedAt
            };
        }

        return Task.CompletedTask;
    }
}
