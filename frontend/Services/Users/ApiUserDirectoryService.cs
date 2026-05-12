using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.Services.Api;

namespace frontend.Services.Users;

public sealed class ApiUserDirectoryService : IUserDirectoryService
{
    private readonly ApiClient _apiClient;

    public ApiUserDirectoryService(ApiClient apiClient)
    {
        _apiClient = apiClient ?? throw new ArgumentNullException(nameof(apiClient));
    }

    public async Task<IReadOnlyList<UserDirectoryItem>> GetShareCandidatesAsync(
        string departmentId,
        string? departmentName,
        string? drawingId,
        string? keyword,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(departmentId);

        string trimmedKeyword = keyword?.Trim() ?? string.Empty;
        string path = trimmedKeyword.Length >= 2
            ? BuildSearchPath(departmentId, drawingId, trimmedKeyword)
            : $"/api/v1/departments/{Uri.EscapeDataString(departmentId.Trim())}/members?skip=0&limit=100";

        UserDirectoryListResponseDto response =
            await _apiClient.GetAsync<UserDirectoryListResponseDto>(path, cancellationToken);

        return response.ReadItems()
            .Select(item => Map(item, departmentId, departmentName))
            .Where(item => !string.IsNullOrWhiteSpace(item.UserId))
            .ToArray();
    }

    private static string BuildSearchPath(string departmentId, string? drawingId, string keyword)
    {
        List<string> parts =
        [
            $"q={Uri.EscapeDataString(keyword)}",
            $"department_id={Uri.EscapeDataString(departmentId.Trim())}",
            "skip=0",
            "limit=50"
        ];

        if (!string.IsNullOrWhiteSpace(drawingId))
        {
            parts.Add($"drawing_id={Uri.EscapeDataString(drawingId.Trim())}");
        }

        return $"/api/v1/users/search?{string.Join("&", parts)}";
    }

    private static UserDirectoryItem Map(UserDirectoryItemDto dto, string departmentId, string? fallbackDepartmentName)
    {
        return new UserDirectoryItem
        {
            UserId = dto.Id ?? string.Empty,
            Name = dto.Name ?? string.Empty,
            Email = dto.LoginId ?? string.Empty,
            DepartmentId = dto.Department?.Id ?? departmentId.Trim(),
            DepartmentName = dto.Department?.Name ?? fallbackDepartmentName ?? string.Empty,
            Role = dto.Role ?? string.Empty
        };
    }

    private sealed class UserDirectoryListResponseDto
    {
        [JsonPropertyName("data")]
        public JsonElement? Data { get; init; }

        [JsonPropertyName("items")]
        public IReadOnlyList<UserDirectoryItemDto>? Items { get; init; }

        [JsonExtensionData]
        public Dictionary<string, JsonElement>? Extra { get; init; }

        public IReadOnlyList<UserDirectoryItemDto> ReadItems()
        {
            if (Items is { Count: > 0 })
            {
                return Items;
            }

            JsonElement? payload = FindPayload();
            if (payload is { ValueKind: JsonValueKind.Array })
            {
                return DeserializeItems(payload.Value);
            }

            JsonElement? items = FindElement(payload, "items", "users", "members", "data");
            return items is { ValueKind: JsonValueKind.Array }
                ? DeserializeItems(items.Value)
                : Array.Empty<UserDirectoryItemDto>();
        }

        private JsonElement? FindPayload()
        {
            if (Data is { ValueKind: JsonValueKind.Object or JsonValueKind.Array })
            {
                return Data;
            }

            if (Extra is null)
            {
                return null;
            }

            foreach ((string key, JsonElement value) in Extra)
            {
                if (string.Equals(key, "data", StringComparison.OrdinalIgnoreCase)
                    && value.ValueKind is JsonValueKind.Object or JsonValueKind.Array)
                {
                    return value;
                }
            }

            return null;
        }

        private static IReadOnlyList<UserDirectoryItemDto> DeserializeItems(JsonElement items)
        {
            return items.EnumerateArray()
                .Where(item => item.ValueKind == JsonValueKind.Object)
                .Select(item => JsonSerializer.Deserialize<UserDirectoryItemDto>(item.GetRawText(), ApiClient.JsonOptions))
                .Where(item => item is not null)
                .Select(item => item!)
                .ToArray();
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

    private sealed class UserDirectoryItemDto
    {
        [JsonPropertyName("id")]
        public string? Id { get; init; }

        [JsonPropertyName("login_id")]
        public string? LoginId { get; init; }

        [JsonPropertyName("name")]
        public string? Name { get; init; }

        [JsonPropertyName("role")]
        public string? Role { get; init; }

        [JsonPropertyName("department")]
        public UserDirectoryDepartmentDto? Department { get; init; }
    }

    private sealed class UserDirectoryDepartmentDto
    {
        [JsonPropertyName("id")]
        public string? Id { get; init; }

        [JsonPropertyName("name")]
        public string? Name { get; init; }
    }
}
