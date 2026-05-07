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

    [JsonPropertyName("code")]
    public string? Code { get; init; }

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

/// <summary>
/// POST /api/v1/departments 요청 본문. 새 부서 추가(어드민 전용, S14P31S306-346).
/// <para>
/// code 는 선택값이며 백엔드는 이를 자동 생성하지 않는다(설계상 nullable + partial unique
/// index WHERE code IS NOT NULL). 시드 부서 코드(ADMIN, ENG-HQ, PROC-DES 등)는 사람이
/// 도메인 지식으로 부여한 의미 약어이므로, 자동 생성 휴리스틱이나 임의 시퀀스로 대체할 수 없다.
/// 따라서 admin UI 에서 코드를 입력받아 함께 전송하거나, 의미 있는 코드가 없을 때는 null 을 보낸다.
/// </para>
/// </summary>
public sealed class CreateDepartmentRequestDto
{
    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    [JsonPropertyName("code")]
    public string? Code { get; init; }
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
/// PATCH /api/v1/departments/{department_id} 요청 본문. 부서명 변경 전용.
/// 빈 값은 보내지 않고, name 만 patch 한다(필요 시 code 도 추가 필드로 확장 가능).
/// </summary>
public sealed class UpdateDepartmentRequestDto
{
    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;
}

/// <summary>PATCH /api/v1/departments/{department_id} 응답 래퍼.</summary>
public sealed class UpdateDepartmentResponseDto
{
    [JsonPropertyName("data")]
    public DepartmentDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}
