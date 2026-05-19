using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.Services.Api;

namespace frontend.Services.Notifications;

public sealed class ApiNotificationService : INotificationService
{
    private const string NotificationsPath = "/api/v1/notifications";

    private readonly ApiClient _apiClient;

    public ApiNotificationService(ApiClient apiClient)
    {
        _apiClient = apiClient ?? throw new ArgumentNullException(nameof(apiClient));
    }

    public async Task<IReadOnlyList<AppNotification>> GetNotificationsAsync(
        int skip,
        int limit,
        bool unreadOnly,
        CancellationToken cancellationToken)
    {
        string path = $"{NotificationsPath}?skip={skip}&limit={limit}&unread_only={unreadOnly.ToString().ToLowerInvariant()}";
        NotificationListResponseDto response =
            await _apiClient.GetAsync<NotificationListResponseDto>(path, cancellationToken);

        return response.Data?.Items?
            .Select(Map)
            .Where(item => !string.IsNullOrWhiteSpace(item.Id))
            .ToArray()
            ?? Array.Empty<AppNotification>();
    }

    public async Task<int> GetUnreadCountAsync(CancellationToken cancellationToken)
    {
        NotificationUnreadCountResponseDto response =
            await _apiClient.GetAsync<NotificationUnreadCountResponseDto>(
                $"{NotificationsPath}/unread-count",
                cancellationToken);

        return Math.Max(0, response.Data?.Unread ?? 0);
    }

    public async Task<AppNotification?> MarkAsReadAsync(
        string notificationId,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(notificationId);

        NotificationReadResponseDto response =
            await _apiClient.PatchJsonAsync<EmptyRequestDto, NotificationReadResponseDto>(
                $"{NotificationsPath}/{Uri.EscapeDataString(notificationId.Trim())}/read",
                new EmptyRequestDto(),
                cancellationToken);

        return response.Data is null ? null : Map(response.Data);
    }

    public async Task<int> MarkAllAsReadAsync(CancellationToken cancellationToken)
    {
        NotificationReadAllResponseDto response =
            await _apiClient.PatchJsonAsync<EmptyRequestDto, NotificationReadAllResponseDto>(
                $"{NotificationsPath}/read-all",
                new EmptyRequestDto(),
                cancellationToken);

        return Math.Max(0, response.Data?.Updated ?? 0);
    }

    private static AppNotification Map(NotificationDto value)
    {
        Dictionary<string, string> payload = ReadPayload(value.Payload);
        AppNotificationType type = ParseType(value.Type);

        return new AppNotification
        {
            Id = value.Id ?? string.Empty,
            Type = type,
            RawType = value.Type ?? string.Empty,
            Title = BuildTitle(type),
            Message = BuildMessage(type, payload),
            TypeLabel = BuildTypeLabel(type),
            IconGlyph = BuildIconGlyph(type),
            CreatedAt = value.CreatedAt ?? DateTimeOffset.Now,
            ReadAt = value.ReadAt,
            Payload = payload,
            IsRead = value.IsRead
        };
    }

    private static AppNotificationType ParseType(string? value)
    {
        return value?.Trim().ToLowerInvariant() switch
        {
            "drawing.completed" => AppNotificationType.DrawingCompleted,
            "grant.requested" => AppNotificationType.GrantRequested,
            "grant.approved" => AppNotificationType.GrantApproved,
            "grant.rejected" => AppNotificationType.GrantRejected,
            _ => AppNotificationType.Unknown
        };
    }

    private static string BuildTitle(AppNotificationType type)
    {
        return type switch
        {
            AppNotificationType.DrawingCompleted => "분석 완료",
            AppNotificationType.GrantRequested => "도면 접근 요청",
            AppNotificationType.GrantApproved => "도면 접근 승인",
            AppNotificationType.GrantRejected => "도면 접근 거절",
            _ => "알림"
        };
    }

    private static string BuildMessage(AppNotificationType type, IReadOnlyDictionary<string, string> payload)
    {
        (string drawingName, string? rawDrawingName, string? drawingCode, string? drawingId) =
            BuildDrawingDisplayName(payload);
        string? backendMessage = FirstNotEmpty(
            Get(payload, "message"),
            Get(payload, "content"),
            Get(payload, "body"));
        if (ShouldUseBackendMessage(backendMessage, rawDrawingName, drawingCode, drawingId))
        {
            return backendMessage!;
        }

        string requesterName = FirstNotEmpty(Get(payload, "requester_name"), "요청자") ?? "요청자";
        string granteeName = FirstNotEmpty(Get(payload, "grantee_name"), "대상 사용자") ?? "대상 사용자";
        string approverName = FirstNotEmpty(Get(payload, "approver_name"), "승인자") ?? "승인자";

        return type switch
        {
            AppNotificationType.DrawingCompleted =>
                $"{drawingName} 분석이 완료되었습니다.",
            AppNotificationType.GrantRequested =>
                $"{requesterName}님이 {granteeName}님에게 {drawingName} 접근 권한을 요청했습니다.",
            AppNotificationType.GrantApproved =>
                $"{approverName}님이 {drawingName} 접근 요청을 승인했습니다.",
            AppNotificationType.GrantRejected =>
                BuildRejectedMessage(approverName, drawingName, Get(payload, "rejection_reason")),
            _ => "새 알림이 도착했습니다."
        };
    }

    private static (string DisplayName, string? RawName, string? Code, string? Id) BuildDrawingDisplayName(
        IReadOnlyDictionary<string, string> payload)
    {
        string? rawName = FirstNotEmpty(
            Get(payload, "drawing_name"),
            Get(payload, "drawing_title"),
            Get(payload, "drawing_display_name"),
            Get(payload, "display_name"),
            Get(payload, "title"),
            Get(payload, "name"),
            Get(payload, "drawing_original_filename"),
            Get(payload, "original_filename"),
            Get(payload, "original_file_name"),
            Get(payload, "file_name"));
        string? code = FirstNotEmpty(
            Get(payload, "drawing_no"),
            Get(payload, "drawing_code"),
            Get(payload, "document_no"));
        string? id = Get(payload, "drawing_id");

        if (!string.IsNullOrWhiteSpace(rawName))
        {
            string displayName = !string.IsNullOrWhiteSpace(code) && !IsSameDrawingValue(rawName, code)
                ? $"{rawName} ({code})"
                : rawName;
            return (displayName, rawName, code, id);
        }

        return (FirstNotEmpty(code, id) ?? "도면", null, code, id);
    }

    private static bool ShouldUseBackendMessage(
        string? message,
        string? rawDrawingName,
        string? drawingCode,
        string? drawingId)
    {
        if (string.IsNullOrWhiteSpace(message))
        {
            return false;
        }

        if (!string.IsNullOrWhiteSpace(rawDrawingName))
        {
            return ContainsDrawingValue(message, rawDrawingName);
        }

        if (!string.IsNullOrWhiteSpace(drawingCode))
        {
            return ContainsDrawingValue(message, drawingCode);
        }

        return string.IsNullOrWhiteSpace(drawingId) || ContainsDrawingValue(message, drawingId);
    }

    private static string BuildRejectedMessage(string approverName, string drawingName, string? reason)
    {
        string message = $"{approverName}님이 {drawingName} 접근 요청을 거절했습니다.";
        return string.IsNullOrWhiteSpace(reason)
            ? message
            : $"{message} 사유: {reason.Trim()}";
    }

    private static string BuildTypeLabel(AppNotificationType type)
    {
        return type switch
        {
            AppNotificationType.DrawingCompleted => "분석",
            AppNotificationType.GrantRequested => "요청",
            AppNotificationType.GrantApproved => "승인",
            AppNotificationType.GrantRejected => "거절",
            _ => "시스템"
        };
    }

    private static string BuildIconGlyph(AppNotificationType type)
    {
        return type switch
        {
            AppNotificationType.DrawingCompleted => "\uE930",
            AppNotificationType.GrantRequested => "\uE72D",
            AppNotificationType.GrantApproved => "\uE73E",
            AppNotificationType.GrantRejected => "\uE711",
            _ => "\uE7F4"
        };
    }

    private static Dictionary<string, string> ReadPayload(JsonElement? payload)
    {
        Dictionary<string, string> values = new(StringComparer.OrdinalIgnoreCase);

        if (payload is not { ValueKind: JsonValueKind.Object })
        {
            return values;
        }

        foreach (JsonProperty property in payload.Value.EnumerateObject())
        {
            values[property.Name] = property.Value.ValueKind == JsonValueKind.String
                ? property.Value.GetString() ?? string.Empty
                : property.Value.ToString();
        }

        return values;
    }

    private static string? Get(IReadOnlyDictionary<string, string> payload, string key)
    {
        return payload.TryGetValue(key, out string? value) && !string.IsNullOrWhiteSpace(value)
            ? value.Trim()
            : null;
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value))?.Trim();
    }

    private static bool ContainsDrawingValue(string message, string value)
    {
        return NormalizeDrawingValue(message).Contains(NormalizeDrawingValue(value), StringComparison.OrdinalIgnoreCase);
    }

    private static bool IsSameDrawingValue(string first, string second)
    {
        return string.Equals(
            NormalizeDrawingValue(first),
            NormalizeDrawingValue(second),
            StringComparison.OrdinalIgnoreCase);
    }

    private static string NormalizeDrawingValue(string value)
    {
        return new string(value.Where(character => !char.IsWhiteSpace(character)).ToArray());
    }

    private sealed class EmptyRequestDto
    {
    }

    private sealed class NotificationListResponseDto
    {
        [JsonPropertyName("data")]
        public NotificationListDataDto? Data { get; init; }

        [JsonPropertyName("message")]
        public string? Message { get; init; }
    }

    private sealed class NotificationListDataDto
    {
        [JsonPropertyName("items")]
        public IReadOnlyList<NotificationDto>? Items { get; init; }

        [JsonPropertyName("total")]
        public int Total { get; init; }

        [JsonPropertyName("skip")]
        public int Skip { get; init; }

        [JsonPropertyName("limit")]
        public int Limit { get; init; }
    }

    private sealed class NotificationReadResponseDto
    {
        [JsonPropertyName("data")]
        public NotificationDto? Data { get; init; }

        [JsonPropertyName("message")]
        public string? Message { get; init; }
    }

    private sealed class NotificationUnreadCountResponseDto
    {
        [JsonPropertyName("data")]
        public NotificationUnreadCountDataDto? Data { get; init; }

        [JsonPropertyName("message")]
        public string? Message { get; init; }
    }

    private sealed class NotificationUnreadCountDataDto
    {
        [JsonPropertyName("unread")]
        public int Unread { get; init; }
    }

    private sealed class NotificationReadAllResponseDto
    {
        [JsonPropertyName("data")]
        public NotificationReadAllDataDto? Data { get; init; }

        [JsonPropertyName("message")]
        public string? Message { get; init; }
    }

    private sealed class NotificationReadAllDataDto
    {
        [JsonPropertyName("updated")]
        public int Updated { get; init; }
    }

    private sealed class NotificationDto
    {
        [JsonPropertyName("id")]
        public string? Id { get; init; }

        [JsonPropertyName("type")]
        public string? Type { get; init; }

        [JsonPropertyName("payload")]
        public JsonElement? Payload { get; init; }

        [JsonPropertyName("is_read")]
        public bool IsRead { get; init; }

        [JsonPropertyName("created_at")]
        public DateTimeOffset? CreatedAt { get; init; }

        [JsonPropertyName("read_at")]
        public DateTimeOffset? ReadAt { get; init; }
    }
}
