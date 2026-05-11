using System;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;

namespace frontend.Services.Api;

public sealed class ApiClient
{
    public static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        NumberHandling = JsonNumberHandling.AllowReadingFromString
    };

    private readonly HttpClient _httpClient;
    private readonly IAuthTokenProvider _authTokenProvider;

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

    public async Task<TResponse> GetAsync<TResponse>(string path, CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Get, path);
        return await SendAsync<TResponse>(request, path, cancellationToken);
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
        CancellationToken cancellationToken)
    {
        using FileStream fileStream = File.OpenRead(filePath);
        using StreamContent fileContent = new(fileStream);
        fileContent.Headers.ContentType = new MediaTypeHeaderValue(GetContentType(filePath));

        using MultipartFormDataContent form = new();
        form.Add(fileContent, "file", Path.GetFileName(filePath));

        using HttpRequestMessage request = CreateRequest(HttpMethod.Post, path);
        request.Content = form;

        return await SendAsync<TResponse>(request, path, cancellationToken);
    }

    public async Task DeleteAsync(string path, CancellationToken cancellationToken)
    {
        using HttpRequestMessage request = CreateRequest(HttpMethod.Delete, path);
        using HttpResponseMessage response = await _httpClient.SendAsync(request, cancellationToken);
        string responseBody = await response.Content.ReadAsStringAsync(cancellationToken);

        if (!response.IsSuccessStatusCode)
        {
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
            throw new ApiException(response.StatusCode, responseBody, path);
        }
    }

    private async Task<TResponse> SendAsync<TResponse>(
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
            throw new ApiException(response.StatusCode, responseBody, path);
        }

        if (typeof(TResponse) == typeof(string))
        {
            return (TResponse)(object)responseBody;
        }

        if (string.IsNullOrWhiteSpace(responseBody))
        {
            return default!;
        }

        return JsonSerializer.Deserialize<TResponse>(responseBody, JsonOptions)
            ?? throw new InvalidOperationException($"API response body is empty or invalid. Path={path}");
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
