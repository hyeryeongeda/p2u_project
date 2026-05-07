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

    public Task RevokeGrantAsync(string grantId, CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(grantId);
        return _apiClient.DeleteAsync($"/api/v1/grants/{Uri.EscapeDataString(grantId)}", cancellationToken);
    }

    public async Task<DrawingAccessGrantItem> CreateGrantAsync(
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

        DrawingGrantResponseDto response =
            await _apiClient.PostJsonAsync<DrawingGrantCreateRequestDto, DrawingGrantResponseDto>(
                $"/api/v1/drawings/{Uri.EscapeDataString(drawingId)}/grants",
                request,
                cancellationToken);

        DrawingGrantListItemDto? grant = response.ReadGrant();
        return grant is null
            ? throw new InvalidOperationException("Grant creation response did not contain grant data.")
            : Map(grant);
    }

    private static DrawingAccessGrantItem Map(DrawingGrantListItemDto value)
    {
        return new DrawingAccessGrantItem
        {
            Id = value.Id ?? string.Empty,
            DrawingId = value.DrawingId ?? string.Empty,
            GranteeUserId = value.GranteeUserId ?? string.Empty,
            Status = value.Status ?? string.Empty,
            Scope = value.Scope ?? string.Empty,
            ExpiresAt = ParseDate(value.ExpiresAt),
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
            JsonElement? items = FindElement(payload, "items", "grants", "data");
            if (items is not { ValueKind: JsonValueKind.Array })
            {
                return Array.Empty<DrawingGrantListItemDto>();
            }

            return items.Value.EnumerateArray()
                .Where(item => item.ValueKind == JsonValueKind.Object)
                .Select(item => JsonSerializer.Deserialize<DrawingGrantListItemDto>(item.GetRawText(), ApiClient.JsonOptions))
                .Where(item => item is not null)
                .Select(item => item!)
                .ToArray();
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

        [JsonPropertyName("status")]
        public string? Status { get; init; }

        [JsonPropertyName("scope")]
        public string? Scope { get; init; }

        [JsonPropertyName("expires_at")]
        public string? ExpiresAt { get; init; }

        [JsonPropertyName("created_at")]
        public string? CreatedAt { get; init; }
    }
}
