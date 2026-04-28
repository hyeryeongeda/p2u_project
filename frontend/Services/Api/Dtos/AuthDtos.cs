using System.Collections.Generic;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace frontend.Services.Api.Dtos;

public sealed class LoginRequestDto
{
    // TODO: Backend login body must be confirmed. Current assumption follows the published
    // API usage: identifier/password/role. Some local backend stubs use username instead.
    [JsonPropertyName("identifier")]
    public string Identifier { get; init; } = string.Empty;

    [JsonPropertyName("password")]
    public string Password { get; init; } = string.Empty;

    [JsonPropertyName("role")]
    public string? Role { get; init; }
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

public sealed class UserMeResponseDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("email")]
    public string? Email { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("role")]
    public string? Role { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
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
