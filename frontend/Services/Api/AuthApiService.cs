using System;
using System.Collections.Generic;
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
        string loginId,
        string password,
        CancellationToken cancellationToken)
    {
        LoginRequestDto request = new()
        {
            LoginId = loginId,
            Password = password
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
    /// 본인 비밀번호 일치 여부만 가볍게 검증한다(마이페이지 비밀번호 변경 카드의 실시간 체크 표시 용도).
    /// 백엔드에 검증 전용 엔드포인트가 없어 /api/v1/auth/login 을 그대로 호출하되,
    /// 응답으로 받는 access token 은 폐기하고 현재 활성 토큰을 보존한다.
    /// 200 → true, 401 → false. 그 외 예외(네트워크/서버 오류)는 그대로 전파.
    /// </summary>
    public async Task<bool> VerifyCurrentPasswordAsync(
        string loginId,
        string password,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(loginId))
        {
            throw new ArgumentException("login_id is required.", nameof(loginId));
        }

        if (string.IsNullOrEmpty(password))
        {
            throw new ArgumentException("password is required.", nameof(password));
        }

        LoginRequestDto request = new()
        {
            LoginId = loginId,
            Password = password
        };

        try
        {
            // 응답 본문은 무시 — token provider 를 건드리지 않아 현재 세션을 그대로 유지한다.
            await _apiClient.PostJsonAsync<LoginRequestDto, LoginResponseDto>(
                "/api/v1/auth/login",
                request,
                cancellationToken);
            return true;
        }
        catch (ApiException ex) when (
            ex.StatusCode == System.Net.HttpStatusCode.Unauthorized
            || ex.StatusCode == System.Net.HttpStatusCode.NotFound
            || ex.StatusCode == System.Net.HttpStatusCode.Forbidden)
        {
            return false;
        }
    }

    /// <summary>
    /// 본인 비밀번호 변경.
    /// PATCH /api/v1/users/me/password ("내 비밀번호 변경 (현재 비밀번호 검증)")
    /// 본문: { current_password, new_password }
    /// 변경 성공 후 백엔드는 invalidate_user_sessions 로 기존 토큰을 무효화한다.
    /// 호출자는 응답 직후 로컬 토큰을 폐기하고 로그인 화면으로 이동시켜야 한다.
    /// </summary>
    public Task<ChangePasswordResponseDto> ChangePasswordAsync(
        string currentPassword,
        string newPassword,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrEmpty(currentPassword))
        {
            throw new ArgumentException("current_password is required.", nameof(currentPassword));
        }

        if (string.IsNullOrEmpty(newPassword))
        {
            throw new ArgumentException("new_password is required.", nameof(newPassword));
        }

        ChangePasswordRequestDto request = new()
        {
            CurrentPassword = currentPassword,
            NewPassword = newPassword
        };

        return _apiClient.PatchJsonAsync<ChangePasswordRequestDto, ChangePasswordResponseDto>(
            "/api/v1/users/me/password",
            request,
            cancellationToken);
    }

    /// <summary>
    /// 회원가입 신청. PENDING 상태의 사용자를 생성한다.
    /// POST /api/v1/auth/signup
    /// 본문: { login_id, password, name, department_id, terms_agreed }
    /// 반환되는 응답 본문은 그대로 호출자에 넘겨 후속 처리(메시지 표시 등)에 사용한다.
    /// </summary>
    public Task<SignUpResponseDto> SignUpAsync(
        string loginId,
        string password,
        string name,
        string departmentId,
        bool termsAgreed,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(loginId))
        {
            throw new ArgumentException("login_id is required.", nameof(loginId));
        }

        if (string.IsNullOrWhiteSpace(password))
        {
            throw new ArgumentException("password is required.", nameof(password));
        }

        if (string.IsNullOrWhiteSpace(name))
        {
            throw new ArgumentException("name is required.", nameof(name));
        }

        if (string.IsNullOrWhiteSpace(departmentId))
        {
            throw new ArgumentException("department_id is required.", nameof(departmentId));
        }

        SignUpRequestDto request = new()
        {
            LoginId = loginId.Trim(),
            Password = password,
            Name = name.Trim(),
            DepartmentId = departmentId.Trim(),
            TermsAgreed = termsAgreed
        };

        return _apiClient.PostJsonAsync<SignUpRequestDto, SignUpResponseDto>(
            "/api/v1/auth/signup",
            request,
            cancellationToken);
    }

    /// <summary>
    /// 부서 목록 조회. 회원가입 폼 부서 콤보박스 로딩용.
    /// GET /api/v1/departments?skip={skip}&limit={limit}
    /// 백엔드 응답: { "data": { "items": [...], "total": N, "skip": s, "limit": l }, "message": "OK" }
    /// 호출자 편의를 위해 data.items 만 추출해 반환한다.
    /// </summary>
    public async Task<IReadOnlyList<DepartmentDto>> GetDepartmentsAsync(
        int skip,
        int limit,
        CancellationToken cancellationToken)
    {
        if (skip < 0)
        {
            throw new ArgumentOutOfRangeException(nameof(skip), "skip must be >= 0.");
        }

        if (limit < 1 || limit > 500)
        {
            throw new ArgumentOutOfRangeException(nameof(limit), "limit must be in [1, 500].");
        }

        string path = $"/api/v1/departments?skip={skip}&limit={limit}";

        DepartmentListResponseDto response = await _apiClient.GetAsync<DepartmentListResponseDto>(
            path,
            cancellationToken);

        return response.Data?.Items ?? new List<DepartmentDto>();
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
