using System;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using frontend.Services.Api.Dtos;

namespace frontend.Services.Api;

public sealed class AuthApiService
{
    private readonly ApiClient _apiClient;
    private readonly IAuthTokenProvider _authTokenProvider;

    public AuthApiService(ApiClient apiClient, IAuthTokenProvider authTokenProvider)
    {
        _apiClient = apiClient;
        _authTokenProvider = authTokenProvider;
    }

    public async Task<string> LoginAsync(
        string identifier,
        string password,
        string? role,
        CancellationToken cancellationToken)
    {
        LoginRequestDto request = new()
        {
            Identifier = identifier,
            Password = password,
            Role = role
        };

        LoginResponseDto response = await _apiClient.PostJsonAsync<LoginRequestDto, LoginResponseDto>(
            "/api/v1/auth/login",
            request,
            cancellationToken);

        string? accessToken = response.AccessToken
            ?? response.AccessTokenSnake
            ?? FindString(response.Data, "accessToken", "access_token", "token");

        if (string.IsNullOrWhiteSpace(accessToken))
        {
            throw new InvalidOperationException("Login response did not contain an access token.");
        }

        _authTokenProvider.SetAccessToken(accessToken);
        return accessToken;
    }

    public Task<UserMeResponseDto> GetCurrentUserAsync(CancellationToken cancellationToken)
    {
        return _apiClient.GetAsync<UserMeResponseDto>("/api/v1/users/me", cancellationToken);
    }

    /// <summary>
    /// 사내 이메일(login_id) 중복 확인.
    /// GET /api/v1/auth/check/login-id?login_id={email}
    /// 사용 가능: data.available == true / 이미 사용 중: data.available == false
    /// </summary>
    public async Task<bool> CheckLoginIdAvailableAsync(string loginId, CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(loginId))
        {
            throw new ArgumentException("login_id is required.", nameof(loginId));
        }

        string encoded = Uri.EscapeDataString(loginId.Trim());
        string path = $"/api/v1/auth/check/login-id?login_id={encoded}";

        CheckLoginIdResponseDto response = await _apiClient.GetAsync<CheckLoginIdResponseDto>(
            path,
            cancellationToken);

        // data.available 가 boolean 으로 직렬화돼 오는 케이스가 정상 경로.
        // 방어적으로 null 인 경우 사용 불가로 간주(상위에서 별도 처리하지 않아도 안전한 기본값).
        return response.Data?.Available ?? false;
    }

    private static string? FindString(JsonElement? element, params string[] names)
    {
        if (element is null || element.Value.ValueKind != JsonValueKind.Object)
        {
            return null;
        }

        foreach (string name in names)
        {
            foreach (JsonProperty property in element.Value.EnumerateObject())
            {
                if (string.Equals(property.Name, name, StringComparison.OrdinalIgnoreCase)
                    && property.Value.ValueKind == JsonValueKind.String)
                {
                    return property.Value.GetString();
                }
            }
        }

        return null;
    }
}
