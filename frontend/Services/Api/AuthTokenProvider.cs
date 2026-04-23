namespace frontend.Services.Api;

public interface IAuthTokenProvider
{
    string? AccessToken { get; }

    void SetAccessToken(string? accessToken);

    void Clear();
}

public sealed class AuthTokenProvider : IAuthTokenProvider
{
    private string? _accessToken;

    public AuthTokenProvider(string? initialAccessToken = null)
    {
        SetAccessToken(initialAccessToken);
    }

    public string? AccessToken => _accessToken;

    public void SetAccessToken(string? accessToken)
    {
        _accessToken = string.IsNullOrWhiteSpace(accessToken)
            ? null
            : accessToken.Trim();
    }

    public void Clear()
    {
        _accessToken = null;
    }
}
