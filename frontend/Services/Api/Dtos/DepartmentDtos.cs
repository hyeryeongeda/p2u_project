using System;
using System.Collections.Generic;
using System.Text.Json.Serialization;

namespace frontend.Services.Api.Dtos;

/// <summary>
/// 부서 한 건. 백엔드 schemas.department.DepartmentResponse 와 1:1.
/// id 는 UUID 문자열, created_at/updated_at 은 ISO8601 datetime 문자열.
/// </summary>
public sealed class DepartmentDto
{
    [JsonPropertyName("id")]
    public string Id { get; init; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    [JsonPropertyName("parent_id")]
    public string? ParentId { get; init; }

    [JsonPropertyName("created_at")]
    public DateTimeOffset? CreatedAt { get; init; }

    [JsonPropertyName("updated_at")]
    public DateTimeOffset? UpdatedAt { get; init; }
}

/// <summary>
/// GET /api/v1/departments 응답의 data 본체.
/// 백엔드 라우터가 { items, total, skip, limit } 로 빚어 반환한다.
/// </summary>
public sealed class DepartmentListDataDto
{
    [JsonPropertyName("items")]
    public List<DepartmentDto> Items { get; init; } = new();

    [JsonPropertyName("total")]
    public int Total { get; init; }

    [JsonPropertyName("skip")]
    public int Skip { get; init; }

    [JsonPropertyName("limit")]
    public int Limit { get; init; }
}

/// <summary>
/// GET /api/v1/departments 응답 표준 래퍼.
/// 백엔드 utils.responses.ok() 가 { data, message } 형태로 감싼다.
/// </summary>
public sealed class DepartmentListResponseDto
{
    [JsonPropertyName("data")]
    public DepartmentListDataDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

/// <summary>GET /api/v1/departments/tree 의 노드. children 으로 계층을 표현한다.</summary>
public sealed class DepartmentTreeNodeDto
{
    [JsonPropertyName("id")]
    public string Id { get; init; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    [JsonPropertyName("parent_id")]
    public string? ParentId { get; init; }

    [JsonPropertyName("children")]
    public List<DepartmentTreeNodeDto> Children { get; init; } = new();
}

/// <summary>GET /api/v1/departments/tree 응답의 data 본체.</summary>
public sealed class DepartmentTreeDataDto
{
    [JsonPropertyName("items")]
    public List<DepartmentTreeNodeDto> Items { get; init; } = new();

    [JsonPropertyName("total")]
    public int Total { get; init; }
}

/// <summary>GET /api/v1/departments/tree 응답 래퍼.</summary>
public sealed class DepartmentTreeResponseDto
{
    [JsonPropertyName("data")]
    public DepartmentTreeDataDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

/// <summary>
/// POST /api/v1/departments 요청 본문. 새 부서 추가(어드민 전용, S14P31S306-346).
/// 백엔드 extra=forbid 계약에 맞춰 name, parent_id 만 전송한다.
/// </summary>
public sealed class CreateDepartmentRequestDto
{
    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    [JsonPropertyName("parent_id")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? ParentId { get; init; }
}

/// <summary>POST /api/v1/departments 응답 래퍼. 생성된 부서를 그대로 반환.</summary>
public sealed class CreateDepartmentResponseDto
{
    [JsonPropertyName("data")]
    public DepartmentDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

/// <summary>
/// PATCH /api/v1/departments/{department_id} 요청 본문.
/// 백엔드 extra=forbid 계약에 맞춰 name, parent_id 만 전송한다.
/// </summary>
public sealed class UpdateDepartmentRequestDto
{
    [JsonPropertyName("name")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? Name { get; init; }
}

/// <summary>
/// PATCH /api/v1/departments/{department_id}/parent 요청 본문.
/// parent_id=null 이면 루트 부서로 변경한다.
/// </summary>
public sealed class UpdateDepartmentParentRequestDto
{
    [JsonPropertyName("parent_id")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? ParentId { get; init; }
}

/// <summary>PATCH /api/v1/departments/{department_id} 응답 래퍼.</summary>
public sealed class UpdateDepartmentResponseDto
{
    [JsonPropertyName("data")]
    public DepartmentDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

/// <summary>POST /api/v1/departments/{department_id}/managers 요청 본문.</summary>
public sealed class AssignDepartmentManagerRequestDto
{
    [JsonPropertyName("user_id")]
    public string UserId { get; init; } = string.Empty;
}

/// <summary>부서장 매핑 응답 본문.</summary>
public sealed class DepartmentManagerDto
{
    [JsonPropertyName("department_id")]
    public string DepartmentId { get; init; } = string.Empty;

    [JsonPropertyName("user_id")]
    public string UserId { get; init; } = string.Empty;

    [JsonPropertyName("assigned_by")]
    public string? AssignedBy { get; init; }

    [JsonPropertyName("assigned_at")]
    public DateTimeOffset? AssignedAt { get; init; }
}

/// <summary>부서장 매핑 생성 응답 래퍼.</summary>
public sealed class DepartmentManagerResponseDto
{
    [JsonPropertyName("data")]
    public DepartmentManagerDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

public sealed class DepartmentPolicyDto
{
    [JsonPropertyName("department_id")]
    public string DepartmentId { get; init; } = string.Empty;

    [JsonPropertyName("share_mode")]
    public string? ShareMode { get; init; }

    [JsonPropertyName("auto_approve_intra_team")]
    public bool AutoApproveIntraTeam { get; init; }

    [JsonPropertyName("auto_approve_cross_team")]
    public bool AutoApproveCrossTeam { get; init; }

    [JsonPropertyName("allow_manager_share_without_owner_consent")]
    public bool AllowManagerShareWithoutOwnerConsent { get; init; } = true;

    [JsonPropertyName("default_grant_duration_days")]
    public int? DefaultGrantDurationDays { get; init; }

    [JsonPropertyName("max_grant_duration_days")]
    public int? MaxGrantDurationDays { get; init; }

    [JsonPropertyName("updated_by")]
    public string? UpdatedBy { get; init; }

    [JsonPropertyName("updated_at")]
    public DateTimeOffset? UpdatedAt { get; init; }
}

public sealed class DepartmentPolicyResponseDto
{
    [JsonPropertyName("data")]
    public DepartmentPolicyDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

public sealed class UpdateDepartmentPolicyRequestDto
{
    [JsonPropertyName("auto_approve_intra_team")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public bool? AutoApproveIntraTeam { get; init; }

    [JsonPropertyName("auto_approve_cross_team")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public bool? AutoApproveCrossTeam { get; init; }

    [JsonPropertyName("allow_manager_share_without_owner_consent")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public bool? AllowManagerShareWithoutOwnerConsent { get; init; }

    [JsonPropertyName("default_grant_duration_days")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public int? DefaultGrantDurationDays { get; init; }

    [JsonPropertyName("max_grant_duration_days")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public int? MaxGrantDurationDays { get; init; }
}
