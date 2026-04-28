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
