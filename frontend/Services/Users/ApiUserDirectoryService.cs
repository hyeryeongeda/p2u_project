using System;
using System.Collections.Generic;
using System.Linq;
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
        public UserDirectoryListDataDto? Data { get; init; }

        [JsonPropertyName("message")]
        public string? Message { get; init; }

        public IReadOnlyList<UserDirectoryItemDto> ReadItems()
        {
            return Data?.Items ?? Array.Empty<UserDirectoryItemDto>();
        }
    }

    private sealed class UserDirectoryListDataDto
    {
        [JsonPropertyName("items")]
        public IReadOnlyList<UserDirectoryItemDto>? Items { get; init; }

        [JsonPropertyName("total")]
        public int Total { get; init; }

        [JsonPropertyName("skip")]
        public int Skip { get; init; }

        [JsonPropertyName("limit")]
        public int Limit { get; init; }
    }

    private sealed class UserDirectoryItemDto
    {
        [JsonPropertyName("id")]
        public string? Id { get; init; }

        [JsonPropertyName("login_id")]
        public string? LoginId { get; init; }

        [JsonPropertyName("name")]
        public string? Name { get; init; }

        // 백엔드 응답 schema: role 은 소문자(admin/manager/engineer) 로 직렬화되어 옴.
        // /api/v1/departments/{dept_id}/members 응답도 동일 필드명을 사용한다.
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
