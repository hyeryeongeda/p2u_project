using System;
using System.Collections.Generic;
using System.Globalization;
using frontend.Core;

namespace frontend.Models;

public enum AppNotificationType
{
    DrawingCompleted,
    GrantRequested,
    GrantApproved,
    GrantRejected,
    Unknown
}

public sealed class AppNotification : ObservableObject
{
    private bool _isRead;

    public string Id { get; init; } = string.Empty;
    public AppNotificationType Type { get; init; } = AppNotificationType.Unknown;
    public string RawType { get; init; } = string.Empty;
    public string Title { get; init; } = string.Empty;
    public string Message { get; init; } = string.Empty;
    public string TypeLabel { get; init; } = string.Empty;
    public string IconGlyph { get; init; } = "\uE7F4";
    public DateTimeOffset CreatedAt { get; init; } = DateTimeOffset.MinValue;
    public DateTimeOffset? ReadAt { get; set; }
    public IReadOnlyDictionary<string, string> Payload { get; init; } = new Dictionary<string, string>();

    public bool IsRead
    {
        get => _isRead;
        set
        {
            if (SetProperty(ref _isRead, value))
            {
                OnPropertyChanged(nameof(IsUnread));
                OnPropertyChanged(nameof(ReadStateLabel));
            }
        }
    }

    public bool IsUnread => !IsRead;

    public string ReadStateLabel => IsRead ? "읽음" : "미읽음";

    public string CreatedAtDisplay => CreatedAt == DateTimeOffset.MinValue
        ? string.Empty
        : CreatedAt.LocalDateTime.ToString("yyyy.MM.dd HH:mm", CultureInfo.CurrentCulture);
}
