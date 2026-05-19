using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Notifications;

public interface INotificationService
{
    Task<IReadOnlyList<AppNotification>> GetNotificationsAsync(
        int skip,
        int limit,
        bool unreadOnly,
        CancellationToken cancellationToken);

    Task<int> GetUnreadCountAsync(CancellationToken cancellationToken);

    Task<AppNotification?> MarkAsReadAsync(
        string notificationId,
        CancellationToken cancellationToken);

    Task<int> MarkAllAsReadAsync(CancellationToken cancellationToken);
}
