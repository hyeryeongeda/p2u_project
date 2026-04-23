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
