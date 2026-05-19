using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Notifications;

public sealed class MockNotificationService : INotificationService
{
    private readonly List<AppNotification> _items =
    [
        new AppNotification
        {
            Id = "mock-notification-1",
            Type = AppNotificationType.DrawingCompleted,
            RawType = "drawing.completed",
            Title = "분석 완료",
            Message = "P2U Demo P&ID.pdf (P2U-DEMO-001) 분석이 완료되었습니다.",
            TypeLabel = "분석",
            IconGlyph = "\uE930",
            CreatedAt = DateTimeOffset.Now.AddMinutes(-12),
            IsRead = false
        },
        new AppNotification
        {
            Id = "mock-notification-2",
            Type = AppNotificationType.GrantRequested,
            RawType = "grant.requested",
            Title = "도면 접근 요청",
            Message = "김엔지니어님이 이매니저님에게 CDU Piping Layout.pdf (CDU-02) 접근 권한을 요청했습니다.",
            TypeLabel = "요청",
            IconGlyph = "\uE72D",
            CreatedAt = DateTimeOffset.Now.AddHours(-1),
            IsRead = false
        },
        new AppNotification
        {
            Id = "mock-notification-3",
            Type = AppNotificationType.GrantApproved,
            RawType = "grant.approved",
            Title = "도면 접근 승인",
            Message = "박매니저님이 FCC Revamp P&ID.pdf (FCC-REV4) 접근 요청을 승인했습니다.",
            TypeLabel = "승인",
            IconGlyph = "\uE73E",
            CreatedAt = DateTimeOffset.Now.AddDays(-1),
            IsRead = true,
            ReadAt = DateTimeOffset.Now.AddHours(-18)
        }
    ];

    public Task<IReadOnlyList<AppNotification>> GetNotificationsAsync(
        int skip,
        int limit,
        bool unreadOnly,
        CancellationToken cancellationToken)
    {
        IReadOnlyList<AppNotification> items = _items
            .Where(item => !unreadOnly || item.IsUnread)
            .OrderByDescending(item => item.CreatedAt)
            .Skip(Math.Max(0, skip))
            .Take(Math.Clamp(limit, 1, 100))
            .Select(Clone)
            .ToArray();

        return Task.FromResult(items);
    }

    public Task<int> GetUnreadCountAsync(CancellationToken cancellationToken)
    {
        return Task.FromResult(_items.Count(item => item.IsUnread));
    }

    public Task<AppNotification?> MarkAsReadAsync(
        string notificationId,
        CancellationToken cancellationToken)
    {
        AppNotification? item = _items.FirstOrDefault(value =>
            string.Equals(value.Id, notificationId, StringComparison.OrdinalIgnoreCase));

        if (item is not null)
        {
            item.IsRead = true;
            item.ReadAt = DateTimeOffset.Now;
        }

        return Task.FromResult(item is null ? null : Clone(item));
    }

    public Task<int> MarkAllAsReadAsync(CancellationToken cancellationToken)
    {
        int updated = 0;
        foreach (AppNotification item in _items.Where(item => item.IsUnread))
        {
            item.IsRead = true;
            item.ReadAt = DateTimeOffset.Now;
            updated++;
        }

        return Task.FromResult(updated);
    }

    private static AppNotification Clone(AppNotification item)
    {
        return new AppNotification
        {
            Id = item.Id,
            Type = item.Type,
            RawType = item.RawType,
            Title = item.Title,
            Message = item.Message,
            TypeLabel = item.TypeLabel,
            IconGlyph = item.IconGlyph,
            CreatedAt = item.CreatedAt,
            ReadAt = item.ReadAt,
            Payload = item.Payload,
            IsRead = item.IsRead
        };
    }
}
