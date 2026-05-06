using System.Collections.Generic;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace frontend.Services.Api.Dtos;

public sealed class LoginRequestDto
{
    // 백엔드 schemas/auth.py 와 일치: { login_id (EmailStr), password }.
    // role 은 받지 않으며, 사용자 권한은 서버가 보유한 사용자 레코드로 판별한다.
    [JsonPropertyName("login_id")]
    public string LoginId { get; init; } = string.Empty;

    [JsonPropertyName("password")]
    public string Password { get; init; } = string.Empty;
}

public sealed class LoginResponseDto
{
    [JsonPropertyName("accessToken")]
    public string? AccessToken { get; init; }

    [JsonPropertyName("access_token")]
    public string? AccessTokenSnake { get; init; }

    [JsonPropertyName("tokenType")]
    public string? TokenType { get; init; }

    [JsonPropertyName("token_type")]
    public string? TokenTypeSnake { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

/// <summary>
/// GET /api/v1/users/me 응답 표준 래퍼.
/// 백엔드 utils.responses.ok() 가 { data, message } 로 감싸 반환한다.
/// </summary>
public sealed class UserMeResponseDto
{
    [JsonPropertyName("data")]
    public UserMeDataDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

/// <summary>
/// /users/me 응답의 data 본체. 백엔드 schemas.user.UserResponse 에 대응.
/// role 은 소문자("admin", "engineer" 등) 로 직렬화되어 옴(enum value).
/// </summary>
public sealed class UserMeDataDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("login_id")]
    public string? LoginId { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("role")]
    public string? Role { get; init; }

    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("department")]
    public UserDepartmentDto? Department { get; init; }

    [JsonPropertyName("terms_agreed_at")]
    public DateTimeOffset? TermsAgreedAt { get; init; }

    [JsonPropertyName("created_at")]
    public DateTimeOffset? CreatedAt { get; init; }

    [JsonPropertyName("updated_at")]
    public DateTimeOffset? UpdatedAt { get; init; }
}

/// <summary>
/// 사용자 응답에 임베드되는 축약 부서 정보(schemas.department.DepartmentBriefResponse).
/// </summary>
public sealed class UserDepartmentDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("code")]
    public string? Code { get; init; }
}

/// <summary>
/// GET /api/v1/auth/check/login-id 응답 래퍼.
/// 응답 예시: { "data": { "login_id": "...", "available": true }, "message": "OK" }
/// </summary>
public sealed class CheckLoginIdResponseDto
{
    [JsonPropertyName("data")]
    public CheckLoginIdDataDto? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }
}

public sealed class CheckLoginIdDataDto
{
    [JsonPropertyName("login_id")]
    public string? LoginId { get; init; }

    [JsonPropertyName("available")]
    public bool Available { get; init; }
}

/// <summary>
/// POST /api/v1/auth/signup 요청 바디.
/// 회원가입 신청(PENDING 사용자 생성). 백엔드 명세 기준 snake_case 필드 사용.
/// </summary>
public sealed class SignUpRequestDto
{
    [JsonPropertyName("login_id")]
    public string LoginId { get; init; } = string.Empty;

    [JsonPropertyName("password")]
    public string Password { get; init; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    [JsonPropertyName("department_id")]
    public string DepartmentId { get; init; } = string.Empty;

    [JsonPropertyName("terms_agreed")]
    public bool TermsAgreed { get; init; }
}

/// <summary>
/// POST /api/v1/auth/signup 응답 래퍼.
/// 응답 스키마는 표준 래퍼({ data, message })를 가정. 정확한 data 필드는 명세 확정 후 보강.
/// </summary>
public sealed class SignUpResponseDto
{
    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

/// <summary>
/// PATCH /api/v1/users/me 요청 바디.
/// 백엔드 스웨거 명세상 "내 정보 수정 (password 만 가능)" — 현재 비밀번호 검증은 서버에서 수행하지 않으며
/// 본문에는 새 비밀번호 한 필드만 받는다. 현재 비밀번호 입력 검증은 클라이언트 UX 차원에서만 수행한다.
/// </summary>
public sealed class ChangePasswordRequestDto
{
    [JsonPropertyName("password")]
    public string Password { get; init; } = string.Empty;
}
