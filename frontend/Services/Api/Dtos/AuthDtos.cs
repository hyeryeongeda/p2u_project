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
