using System.Collections.Generic;
using System.Text.Json.Serialization;

namespace frontend.Services.Api.Dtos;

/// <summary>
/// GET /api/v1/admin/users/pending 응답의 data 본체.
/// 다른 페이지네이션 응답들과 동일한 { items, total, skip, limit } 패턴을 가정.
/// 실제 응답 모양이 다르면 이 타입만 보강하면 된다.
/// </summary>
public sealed class PendingUserListDataDto
{
    [JsonPropertyName("items")]
    public List<UserMeDataDto> Items { get; init; } = new();

    [JsonPropertyName("total")]
    public int Total { get; init; }

    [JsonPropertyName("skip")]
    public int Skip { get; init; }

    [JsonPropertyName("limit")]
    public int Limit { get; init; }
}

/// <summary>
/// GET /api/v1/admin/users/pending 응답 표준 래퍼.
/// </summary>
public sealed class PendingUserListResponseDto
{
    [JsonPropertyName("data")]
    public PendingUserListDataDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

/// <summary>
/// PATCH /api/v1/admin/users/{user_id}/approve 요청 본문.
/// 부서를 변경할 때만 department_id 를 포함해 보낸다(기본값은 신청 시 부서 그대로).
/// 변경하지 않을 때는 직렬화에서 제외 → 본문에 "department_id": null 이 함께 가지 않도록 보장.
/// </summary>
public sealed class ApproveUserRequestDto
{
    [JsonPropertyName("department_id")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? DepartmentId { get; init; }
}

/// <summary>
/// GET /api/v1/admin/users 응답의 data 본체. PendingUserList 와 동일 구조이지만
/// 의미가 다르므로(전체/필터된 사용자 목록) 별도 타입으로 분리한다.
/// </summary>
public sealed class AdminUserListDataDto
{
    [JsonPropertyName("items")]
    public List<UserMeDataDto> Items { get; init; } = new();

    [JsonPropertyName("total")]
    public int Total { get; init; }

    [JsonPropertyName("skip")]
    public int Skip { get; init; }

    [JsonPropertyName("limit")]
    public int Limit { get; init; }
}

/// <summary>GET /api/v1/admin/users 응답 표준 래퍼.</summary>
public sealed class AdminUserListResponseDto
{
    [JsonPropertyName("data")]
    public AdminUserListDataDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

/// <summary>
/// PATCH /api/v1/admin/users/{user_id} 요청 본문. 부서/권한/상태 중 변경하려는 필드만 채워 보낸다.
/// null 인 필드는 직렬화에서 제외되어 서버는 변경하지 않는다(JsonIgnoreCondition.WhenWritingNull 사용).
/// </summary>
public sealed class UpdateAdminUserRequestDto
{
    [JsonPropertyName("department_id")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? DepartmentId { get; init; }

    [JsonPropertyName("role")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? Role { get; init; }

    [JsonPropertyName("status")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? Status { get; init; }
}

/// <summary>PATCH /api/v1/admin/users/{user_id} 응답 래퍼. 갱신된 사용자 정보를 그대로 반환.</summary>
public sealed class UpdateAdminUserResponseDto
{
    [JsonPropertyName("data")]
    public UserMeDataDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

/// <summary>
/// DELETE /api/v1/admin/users 요청 본문. 백엔드 schemas.user.AdminUserDeleteRequest 와 1:1.
/// 식별자를 URL path 가 아닌 body 로 받는 백엔드 명세에 맞춘다.
/// </summary>
public sealed class AdminUserDeleteRequestDto
{
    [JsonPropertyName("user_id")]
    public string UserId { get; init; } = string.Empty;
}
