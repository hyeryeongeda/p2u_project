using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.Services.Api;

namespace frontend.Services.Drawings;

public sealed class ApiDrawingAccessGrantService : IDrawingAccessGrantService
{
    private readonly ApiClient _apiClient;

    public ApiDrawingAccessGrantService(ApiClient apiClient)
    {
        _apiClient = apiClient ?? throw new ArgumentNullException(nameof(apiClient));
    }

    public bool SupportsMutations => true;

    public async Task<IReadOnlyList<DrawingAccessGrantItem>> GetDrawingGrantsAsync(
        string drawingId,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);

        DrawingGrantListResponseDto response =
            await _apiClient.GetAsync<DrawingGrantListResponseDto>(
                $"/api/v1/drawings/{Uri.EscapeDataString(drawingId)}/grants",
                cancellationToken);

        return response.ReadItems()
            .Select(Map)
            .Where(item => !string.IsNullOrWhiteSpace(item.Id))
            .ToArray();
    }

    public async Task<IReadOnlyList<DrawingAccessGrantItem>> GetIncomingGrantRequestsAsync(
        CancellationToken cancellationToken)
    {
        DrawingGrantListResponseDto response =
            await _apiClient.GetAsync<DrawingGrantListResponseDto>(
                "/api/v1/grants/incoming?skip=0&limit=100",
                cancellationToken);

        return response.ReadItems()
            .Select(Map)
            .Where(item => !string.IsNullOrWhiteSpace(item.Id))
            .ToArray();
    }

    public async Task<IReadOnlyList<DrawingAccessGrantItem>> GetOutgoingGrantRequestsAsync(
        CancellationToken cancellationToken)
    {
        DrawingGrantListResponseDto response =
            await _apiClient.GetAsync<DrawingGrantListResponseDto>(
                "/api/v1/grants/outgoing?skip=0&limit=100",
                cancellationToken);

        return response.ReadItems()
            .Select(Map)
            .Where(item => !string.IsNullOrWhiteSpace(item.Id))
            .ToArray();
    }

    public Task RevokeGrantAsync(string grantId, CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(grantId);
        return _apiClient.DeleteAsync($"/api/v1/grants/{Uri.EscapeDataString(grantId)}", cancellationToken);
    }

    public async Task<IReadOnlyList<DrawingAccessGrantItem>> CreateGrantAsync(
        string drawingId,
        string granteeUserId,
        int? durationDays,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        ArgumentException.ThrowIfNullOrWhiteSpace(granteeUserId);

        DrawingGrantCreateRequestDto request = new()
        {
            GranteeUserId = granteeUserId.Trim(),
            DurationDays = durationDays
        };

        DrawingGrantListResponseDto response =
            await _apiClient.PostJsonAsync<DrawingGrantCreateRequestDto, DrawingGrantListResponseDto>(
                $"/api/v1/drawings/{Uri.EscapeDataString(drawingId)}/grants",
                request,
                cancellationToken);

        return response.ReadItems()
            .Select(Map)
            .Where(item => !string.IsNullOrWhiteSpace(item.Id))
            .ToArray();
    }

    public async Task<DrawingAccessGrantItem> ApproveGrantAsync(
        string grantId,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(grantId);

        DrawingGrantResponseDto response =
            await _apiClient.PatchJsonAsync<EmptyRequestDto, DrawingGrantResponseDto>(
                $"/api/v1/grants/{Uri.EscapeDataString(grantId)}/approve",
                new EmptyRequestDto(),
                cancellationToken);

        DrawingGrantListItemDto? grant = response.ReadGrant();
        return grant is null
            ? throw new InvalidOperationException("Grant approval response did not contain grant data.")
            : Map(grant);
    }

    public async Task<DrawingAccessGrantItem> RejectGrantAsync(
        string grantId,
        string? reason,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(grantId);

        DrawingGrantResponseDto response =
            await _apiClient.PatchJsonAsync<DrawingGrantRejectRequestDto, DrawingGrantResponseDto>(
                $"/api/v1/grants/{Uri.EscapeDataString(grantId)}/reject",
                new DrawingGrantRejectRequestDto { Reason = reason },
                cancellationToken);

        DrawingGrantListItemDto? grant = response.ReadGrant();
        return grant is null
            ? throw new InvalidOperationException("Grant rejection response did not contain grant data.")
            : Map(grant);
    }

    private static DrawingAccessGrantItem Map(DrawingGrantListItemDto value)
    {
        return new DrawingAccessGrantItem
        {
            Id = value.Id ?? string.Empty,
            DrawingId = value.DrawingId ?? string.Empty,
            GranteeUserId = value.GranteeUserId ?? string.Empty,
            // 백엔드 실제 필드(grantee_user_name)를 우선 사용하고, 호환 필드를 순서대로 폴백한다.
            GranteeName = FirstNotEmpty(value.GranteeName, value.GranteeUserName, value.UserName, value.Name, value.TargetUserName) ?? string.Empty,
            GranteeDisplayName = FirstNotEmpty(value.GranteeDisplayName, value.DisplayName) ?? string.Empty,
            // 백엔드 실제 필드(grantee_user_email)를 우선 사용하고, 호환 필드를 순서대로 폴백한다.
            GranteeEmail = FirstNotEmpty(value.GranteeEmail, value.GranteeUserEmail, value.Email, value.TargetUserEmail) ?? string.Empty,
            GranteeDepartmentId = FirstNotEmpty(
                value.GranteeDepartmentId,
                ReadDepartmentField(value.Department, "id", "department_id")) ?? string.Empty,
            GranteeDepartmentName = FirstNotEmpty(
                value.GranteeDepartmentName,
                value.DepartmentName,
                value.TargetDepartmentName,
                ReadDepartmentField(value.Department, "name", "department_name")) ?? string.Empty,
            GranteeRole = FirstNotEmpty(value.GranteeRole, value.GranteePosition) ?? string.Empty,
            GranteePosition = value.GranteePosition ?? string.Empty,
            RequestedBy = value.RequestedBy ?? string.Empty,
            ApproverUserId = value.ApproverUserId ?? string.Empty,
            Status = value.Status ?? string.Empty,
            Scope = value.Scope ?? string.Empty,
            LcaDepartmentId = value.LcaDepartmentId ?? string.Empty,
            ExpiresAt = ParseDate(value.ExpiresAt),
            ApprovedAt = ParseDate(value.ApprovedAt),
            RejectedAt = ParseDate(value.RejectedAt),
            RevokedAt = ParseDate(value.RevokedAt),
            RejectionReason = value.RejectionReason ?? string.Empty,
            CreatedAt = ParseDate(value.CreatedAt) ?? DateTime.MinValue
        };
    }

    private static DateTime? ParseDate(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        if (DateTimeOffset.TryParse(
            value,
            CultureInfo.InvariantCulture,
            DateTimeStyles.AssumeUniversal,
            out DateTimeOffset offset))
        {
            return offset.LocalDateTime;
        }

        return DateTime.TryParse(
            value,
            CultureInfo.InvariantCulture,
            DateTimeStyles.AssumeLocal,
            out DateTime dateTime)
            ? dateTime
            : null;
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value))?.Trim();
    }

    private static string? ReadDepartmentField(JsonElement? department, params string[] names)
    {
        if (department is null)
        {
            return null;
        }

        if (department.Value.ValueKind == JsonValueKind.String)
        {
            return department.Value.GetString();
        }

        if (department.Value.ValueKind != JsonValueKind.Object)
        {
            return null;
        }

        foreach (string name in names)
        {
            foreach (JsonProperty property in department.Value.EnumerateObject())
            {
                if (!string.Equals(property.Name, name, StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }

                return property.Value.ValueKind == JsonValueKind.String
                    ? property.Value.GetString()
                    : property.Value.ToString();
            }
        }

        return null;
    }

    private sealed class DrawingGrantListResponseDto
    {
        [JsonPropertyName("items")]
        public IReadOnlyList<DrawingGrantListItemDto>? Items { get; init; }

        [JsonPropertyName("data")]
        public JsonElement? Data { get; init; }

        [JsonExtensionData]
        public Dictionary<string, JsonElement>? Extra { get; init; }

        public IReadOnlyList<DrawingGrantListItemDto> ReadItems()
        {
            if (Items is { Count: > 0 })
            {
                return Items;
            }

            JsonElement? payload = FindPayload(Data, Extra);
            if (payload is { ValueKind: JsonValueKind.Array })
            {
                return DeserializeItems(payload.Value);
            }

            JsonElement? items = FindElement(payload, "items", "grants", "data");
            if (items is { ValueKind: JsonValueKind.Array })
            {
                return DeserializeItems(items.Value);
            }

            if (payload is { ValueKind: JsonValueKind.Object } && LooksLikeGrant(payload.Value))
            {
                DrawingGrantListItemDto? item =
                    JsonSerializer.Deserialize<DrawingGrantListItemDto>(
                        payload.Value.GetRawText(),
                        ApiClient.JsonOptions);

                return item is null
                    ? Array.Empty<DrawingGrantListItemDto>()
                    : new[] { item };
            }

            return Array.Empty<DrawingGrantListItemDto>();
        }

        private static IReadOnlyList<DrawingGrantListItemDto> DeserializeItems(JsonElement items)
        {
            return items.EnumerateArray()
                .Where(item => item.ValueKind == JsonValueKind.Object)
                .Select(item => JsonSerializer.Deserialize<DrawingGrantListItemDto>(item.GetRawText(), ApiClient.JsonOptions))
                .Where(item => item is not null)
                .Select(item => item!)
                .ToArray();
        }

        private static bool LooksLikeGrant(JsonElement element)
        {
            return FindElement(element, "id", "drawing_id", "grantee_user_id") is not null;
        }

        private static JsonElement? FindPayload(
            JsonElement? data,
            Dictionary<string, JsonElement>? extra)
        {
            if (data is { ValueKind: JsonValueKind.Object })
            {
                return data;
            }

            if (extra is null)
            {
                return null;
            }

            foreach ((string key, JsonElement value) in extra)
            {
                if (string.Equals(key, "data", StringComparison.OrdinalIgnoreCase)
                    && value.ValueKind == JsonValueKind.Object)
                {
                    return value;
                }
            }

            return null;
        }

        private static JsonElement? FindElement(JsonElement? element, params string[] names)
        {
            if (element is not { ValueKind: JsonValueKind.Object })
            {
                return null;
            }

            foreach (string name in names)
            {
                foreach (JsonProperty property in element.Value.EnumerateObject())
                {
                    if (string.Equals(property.Name, name, StringComparison.OrdinalIgnoreCase))
                    {
                        return property.Value;
                    }
                }
            }

            return null;
        }
    }

    private sealed class DrawingGrantCreateRequestDto
    {
        [JsonPropertyName("grantee_user_id")]
        public string GranteeUserId { get; init; } = string.Empty;

        [JsonPropertyName("duration_days")]
        public int? DurationDays { get; init; }
    }

    private sealed class EmptyRequestDto
    {
    }

    private sealed class DrawingGrantRejectRequestDto
    {
        [JsonPropertyName("reason")]
        public string? Reason { get; init; }
    }

    private sealed class DrawingGrantResponseDto
    {
        [JsonPropertyName("data")]
        public JsonElement? Data { get; init; }

        [JsonExtensionData]
        public Dictionary<string, JsonElement>? Extra { get; init; }

        public DrawingGrantListItemDto? ReadGrant()
        {
            JsonElement? payload = Data is { ValueKind: JsonValueKind.Object }
                ? Data
                : FindExtraData();

            return payload is { ValueKind: JsonValueKind.Object }
                ? JsonSerializer.Deserialize<DrawingGrantListItemDto>(payload.Value.GetRawText(), ApiClient.JsonOptions)
                : null;
        }

        private JsonElement? FindExtraData()
        {
            if (Extra is null)
            {
                return null;
            }

            foreach ((string key, JsonElement value) in Extra)
            {
                if (string.Equals(key, "data", StringComparison.OrdinalIgnoreCase)
                    && value.ValueKind == JsonValueKind.Object)
                {
                    return value;
                }
            }

            return null;
        }
    }

    private sealed class DrawingGrantListItemDto
    {
        [JsonPropertyName("id")]
        public string? Id { get; init; }

        [JsonPropertyName("drawing_id")]
        public string? DrawingId { get; init; }

        [JsonPropertyName("grantee_user_id")]
        public string? GranteeUserId { get; init; }

        [JsonPropertyName("grantee_name")]
        public string? GranteeName { get; init; }

        [JsonPropertyName("grantee_display_name")]
        public string? GranteeDisplayName { get; init; }

        [JsonPropertyName("grantee_email")]
        public string? GranteeEmail { get; init; }

        [JsonPropertyName("grantee_department_id")]
        public string? GranteeDepartmentId { get; init; }

        [JsonPropertyName("grantee_department_name")]
        public string? GranteeDepartmentName { get; init; }

        [JsonPropertyName("grantee_role")]
        public string? GranteeRole { get; init; }

        [JsonPropertyName("grantee_position")]
        public string? GranteePosition { get; init; }

        [JsonPropertyName("display_name")]
        public string? DisplayName { get; init; }

        // 백엔드 GrantResponse / GrantListItem 의 실제 필드명 (grantee_user_name, grantee_user_email).
        // 기존 호환 필드(grantee_name, user_name 등)가 비어 있을 때 이 값을 우선 대체 소스로 사용한다.
        [JsonPropertyName("grantee_user_name")]
        public string? GranteeUserName { get; init; }

        [JsonPropertyName("grantee_user_email")]
        public string? GranteeUserEmail { get; init; }

        [JsonPropertyName("user_name")]
        public string? UserName { get; init; }

        [JsonPropertyName("name")]
        public string? Name { get; init; }

        [JsonPropertyName("email")]
        public string? Email { get; init; }

        [JsonPropertyName("department_name")]
        public string? DepartmentName { get; init; }

        [JsonPropertyName("department")]
        public JsonElement? Department { get; init; }

        [JsonPropertyName("target_user_name")]
        public string? TargetUserName { get; init; }

        [JsonPropertyName("target_user_email")]
        public string? TargetUserEmail { get; init; }

        [JsonPropertyName("target_department_name")]
        public string? TargetDepartmentName { get; init; }

        [JsonPropertyName("requested_by")]
        public string? RequestedBy { get; init; }

        [JsonPropertyName("approver_user_id")]
        public string? ApproverUserId { get; init; }

        [JsonPropertyName("status")]
        public string? Status { get; init; }

        [JsonPropertyName("scope")]
        public string? Scope { get; init; }

        [JsonPropertyName("lca_department_id")]
        public string? LcaDepartmentId { get; init; }

        [JsonPropertyName("expires_at")]
        public string? ExpiresAt { get; init; }

        [JsonPropertyName("approved_at")]
        public string? ApprovedAt { get; init; }

        [JsonPropertyName("rejected_at")]
        public string? RejectedAt { get; init; }

        [JsonPropertyName("revoked_at")]
        public string? RevokedAt { get; init; }

        [JsonPropertyName("rejection_reason")]
        public string? RejectionReason { get; init; }

        [JsonPropertyName("created_at")]
        public string? CreatedAt { get; init; }
    }
}
