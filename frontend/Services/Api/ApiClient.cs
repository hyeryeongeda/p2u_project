using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;

namespace frontend.Services.Api;

public sealed record ApiResponse<TResponse>(TResponse Body, System.Net.HttpStatusCode StatusCode);

public sealed class ApiClient
{
    public static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        NumberHandling = JsonNumberHandling.AllowReadingFromString
            | JsonNumberHandling.AllowNamedFloatingPointLiterals
    };

    private readonly HttpClient _httpClient;
    private readonly IAuthTokenProvider _authTokenProvider;
    private IApiAuthEventSink? _authEventSink;

    public ApiClient(string baseUrl, IAuthTokenProvider authTokenProvider, HttpClient? httpClient = null)
    {
        if (string.IsNullOrWhiteSpace(baseUrl))
        {
            throw new ArgumentException("API base URL is required.", nameof(baseUrl));
        }

        _authTokenProvider = authTokenProvider ?? throw new ArgumentNullException(nameof(authTokenProvider));
        _httpClient = httpClient ?? new HttpClient();
        _httpClient.BaseAddress = EnsureTrailingSlash(new Uri(baseUrl, UriKind.Absolute));
        _httpClient.Timeout = TimeSpan.FromSeconds(100);
    }

    public string BaseUrl => _httpClient.BaseAddress?.ToString() ?? string.Empty;

    /// <summary>
    /// 401/403 응답을 가로채는 sink 를 주입한다. NavigationService 와 AppSession 이 모두 만들어진 뒤
    /// App.xaml.cs 의 부트스트랩 단계에서 호출한다(생성자에서 받지 않는 이유: ApiClient 가 nav/session 의
    /// 생성 순서보다 앞에 있어야 ApiAuthEventSink 가 NavigationService 를 받을 수 있기 때문).
    /// 같은 ApiClient 인스턴스에 두 번 주입되면 마지막 sink 가 활성화된다.
    /// </summary>
    public void SetAuthEventSink(IApiAuthEventSink sink)
    {
        _authEventSink = sink ?? throw new ArgumentNullException(nameof(sink));
    }

    public async Task<TResponse> GetAsync<TResponse>(string path, CancellationToken cancellationToken)
    {
        ApiResponse<TResponse> response = await GetWithStatusAsync<TResponse>(path, cancellationToken);
        return response.Body;
    }

    public async Task<ApiResponse<TResponse>> GetWithStatusAsync<TResponse>(string path, CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Get, path);
        return await SendWithStatusAsync<TResponse>(request, path, cancellationToken);
    }

    public async Task<TResponse> PostAsync<TResponse>(string path, CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Post, path);
        return await SendAsync<TResponse>(request, path, cancellationToken);
    }

    public async Task<TResponse> PostJsonAsync<TRequest, TResponse>(
        string path,
        TRequest body,
        CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Post, path);
        string json = JsonSerializer.Serialize(body, JsonOptions);
        request.Content = new StringContent(json, Encoding.UTF8, "application/json");
        return await SendAsync<TResponse>(request, path, cancellationToken);
    }

    public async Task<TResponse> PatchJsonAsync<TRequest, TResponse>(
        string path,
        TRequest body,
        CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Patch, path);
        string json = JsonSerializer.Serialize(body, JsonOptions);
        request.Content = new StringContent(json, Encoding.UTF8, "application/json");
        return await SendAsync<TResponse>(request, path, cancellationToken);
    }

    public async Task<TResponse> PutJsonAsync<TRequest, TResponse>(
        string path,
        TRequest body,
        CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Put, path);
        string json = JsonSerializer.Serialize(body, JsonOptions);
        request.Content = new StringContent(json, Encoding.UTF8, "application/json");
        return await SendAsync<TResponse>(request, path, cancellationToken);
    }

    public async Task<TResponse> PostMultipartAsync<TResponse>(
        string path,
        string filePath,
        IReadOnlyDictionary<string, string?>? formFields,
        CancellationToken cancellationToken)
    {
        using FileStream fileStream = File.OpenRead(filePath);
        using StreamContent fileContent = new(fileStream);
        fileContent.Headers.ContentType = new MediaTypeHeaderValue(GetContentType(filePath));

        using MultipartFormDataContent form = new();
        foreach ((string name, string? value) in formFields ?? new Dictionary<string, string?>())
        {
            if (!string.IsNullOrWhiteSpace(name) && !string.IsNullOrWhiteSpace(value))
            {
                form.Add(new StringContent(value), name);
            }
        }
        form.Add(fileContent, "file", Path.GetFileName(filePath));

        using HttpRequestMessage request = CreateRequest(HttpMethod.Post, path);
        request.Content = form;

        return await SendAsync<TResponse>(request, path, cancellationToken);
    }

    public Task<TResponse> PostMultipartAsync<TResponse>(
        string path,
        string filePath,
        CancellationToken cancellationToken)
    {
        return PostMultipartAsync<TResponse>(path, filePath, formFields: null, cancellationToken);
    }

    public async Task DeleteAsync(string path, CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Delete, path);
        using HttpResponseMessage response = await _httpClient.SendAsync(request, cancellationToken);
        string responseBody = await response.Content.ReadAsStringAsync(cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            NotifyAuthEventIfNeeded(response.StatusCode, path);
            throw new ApiException(response.StatusCode, responseBody, path);
        }
    }

    /// <summary>
    /// DELETE 요청에 JSON 본문을 함께 보낸다. 백엔드가 식별자를 path 가 아닌 body 로
    /// 받는 케이스(예: DELETE /api/v1/admin/users with {"user_id": "..."})에 사용.
    /// 응답이 비어 있어도 안전하다.
    /// </summary>
    public async Task DeleteJsonAsync<TRequest>(
        string path,
        TRequest body,
        CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Delete, path);
        string json = JsonSerializer.Serialize(body, JsonOptions);
        request.Content = new StringContent(json, Encoding.UTF8, "application/json");

        using HttpResponseMessage response = await _httpClient.SendAsync(request, cancellationToken);
        string responseBody = await response.Content.ReadAsStringAsync(cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            NotifyAuthEventIfNeeded(response.StatusCode, path);
            throw new ApiException(response.StatusCode, responseBody, path);
        }
    }

    private async Task<TResponse> SendAsync<TResponse>(
        HttpRequestMessage request,
        string path,
        CancellationToken cancellationToken)
    {
        ApiResponse<TResponse> response = await SendWithStatusAsync<TResponse>(request, path, cancellationToken);
        return response.Body;
    }

    private async Task<ApiResponse<TResponse>> SendWithStatusAsync<TResponse>(
        HttpRequestMessage request,
        string path,
        CancellationToken cancellationToken)
    {
        using HttpResponseMessage response = await _httpClient.SendAsync(
            request,
            HttpCompletionOption.ResponseHeadersRead,
            cancellationToken);

        string responseBody = await response.Content.ReadAsStringAsync(cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
            NotifyAuthEventIfNeeded(response.StatusCode, path);
            throw new ApiException(response.StatusCode, responseBody, path);
        }

        if (typeof(TResponse) == typeof(string))
        {
            return new ApiResponse<TResponse>((TResponse)(object)responseBody, response.StatusCode);
        }

        if (string.IsNullOrWhiteSpace(responseBody))
        {
            return new ApiResponse<TResponse>(default!, response.StatusCode);
        }

        TResponse body = JsonSerializer.Deserialize<TResponse>(responseBody, JsonOptions)
            ?? throw new InvalidOperationException($"API response body is empty or invalid. Path={path}");
        return new ApiResponse<TResponse>(body, response.StatusCode);
    }

    /// <summary>
    /// 응답 상태가 401/403 이면 등록된 sink 에 통지한다. sink 내부 예외는 본 호출자에게 영향을 주지 않도록 흡수한다
    /// (sink 가 던지더라도 원래의 ApiException 가 우선 호출자에게 도달해야 한다).
    /// </summary>
    private void NotifyAuthEventIfNeeded(System.Net.HttpStatusCode statusCode, string requestPath)
    {
        IApiAuthEventSink? sink = _authEventSink;
        if (sink is null) { return; }

        try
        {
            if (statusCode == System.Net.HttpStatusCode.Unauthorized)
            {
                sink.OnUnauthorized(requestPath);
            }
            else if (statusCode == System.Net.HttpStatusCode.Forbidden)
            {
                sink.OnForbidden(requestPath);
            }
        }
        catch
        {
            // 의도적으로 무시. sink 동작이 실패해도 호출자는 원래의 ApiException 으로 흐름이 이어진다.
        }
    }

    private HttpRequestMessage CreateRequest(HttpMethod method, string path)
    {
        HttpRequestMessage request = new(method, BuildUri(path));
        request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));

        if (!string.IsNullOrWhiteSpace(_authTokenProvider.AccessToken))
        {
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", _authTokenProvider.AccessToken);
        }

        return request;
    }

    private Uri BuildUri(string path)
    {
        string relativePath = path.TrimStart('/');
        Uri baseAddress = _httpClient.BaseAddress
            ?? throw new InvalidOperationException("HTTP client base address is not configured.");

        string basePath = baseAddress.AbsolutePath.Trim('/');

        if (!string.IsNullOrWhiteSpace(basePath))
        {
            if (string.Equals(relativePath, basePath, StringComparison.OrdinalIgnoreCase))
            {
                relativePath = string.Empty;
            }
            else if (relativePath.StartsWith(basePath + "/", StringComparison.OrdinalIgnoreCase))
            {
                relativePath = relativePath[(basePath.Length + 1)..];
            }
            else if (basePath.Contains("api/v1", StringComparison.OrdinalIgnoreCase)
                && relativePath.StartsWith("api/v1/", StringComparison.OrdinalIgnoreCase))
            {
                relativePath = relativePath["api/v1/".Length..];
            }
            else if (basePath.EndsWith("api/v1", StringComparison.OrdinalIgnoreCase)
                && string.Equals(relativePath, "api/v1", StringComparison.OrdinalIgnoreCase))
            {
                relativePath = string.Empty;
            }
        }

        return string.IsNullOrWhiteSpace(relativePath)
            ? baseAddress
            : new Uri(baseAddress, relativePath);
    }

    private static Uri EnsureTrailingSlash(Uri uri)
    {
        string value = uri.ToString();
        return value.EndsWith("/", StringComparison.Ordinal)
            ? uri
            : new Uri(value + "/", UriKind.Absolute);
    }

    private static string GetContentType(string filePath)
    {
        return Path.GetExtension(filePath).ToLowerInvariant() switch
        {
            ".pdf" => "application/pdf",
            ".dxf" => "application/dxf",
            ".dwg" => "application/octet-stream",
            _ => "application/octet-stream"
        };
    }
}
