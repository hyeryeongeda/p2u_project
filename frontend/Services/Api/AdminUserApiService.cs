using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using frontend.Services.Api.Dtos;

namespace frontend.Services.Api;

/// <summary>
/// 관리자 전용 사용자 관리 엔드포인트 클라이언트.
/// 백엔드 라우터: /api/v1/admin/users/* (admin 권한 필요).
/// </summary>
public sealed class AdminUserApiService
{
    private readonly ApiClient _apiClient;

    public AdminUserApiService(ApiClient apiClient)
    {
        _apiClient = apiClient ?? throw new ArgumentNullException(nameof(apiClient));
    }

    /// <summary>
    /// 가입 대기(PENDING) 사용자 목록.
    /// GET /api/v1/admin/users/pending?skip={skip}&limit={limit}
    /// 호출자 편의를 위해 data.items 만 반환하되, total 도 함께 돌려준다(탭/배지 카운트용).
    /// </summary>
    public async Task<(IReadOnlyList<UserMeDataDto> Items, int Total)> GetPendingUsersAsync(
        int skip,
        int limit,
        CancellationToken cancellationToken)
    {
        if (skip < 0)
        {
            throw new ArgumentOutOfRangeException(nameof(skip), "skip must be >= 0.");
        }

        if (limit < 1)
        {
            throw new ArgumentOutOfRangeException(nameof(limit), "limit must be >= 1.");
        }

        string path = $"/api/v1/admin/users/pending?skip={skip}&limit={limit}";

        PendingUserListResponseDto response = await _apiClient.GetAsync<PendingUserListResponseDto>(
            path,
            cancellationToken);

        IReadOnlyList<UserMeDataDto> items = response.Data?.Items ?? new List<UserMeDataDto>();
        int total = response.Data?.Total ?? items.Count;
        return (items, total);
    }

    /// <summary>
    /// 관리자 사용자 단건 조회. 부서장 등록/해제처럼 다른 엔드포인트가 role 을 바꾼 뒤 최신 행 상태를 다시 맞출 때 사용한다.
    /// GET /api/v1/admin/users/{user_id}
    /// </summary>
    public async Task<UserMeDataDto> GetUserAsync(
        string userId,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(userId))
        {
            throw new ArgumentException("userId is required.", nameof(userId));
        }

        string path = $"/api/v1/admin/users/{Uri.EscapeDataString(userId.Trim())}";
        UpdateAdminUserResponseDto response =
            await _apiClient.GetAsync<UpdateAdminUserResponseDto>(
                path,
                cancellationToken);

        if (response.Data is null)
        {
            throw new InvalidOperationException("사용자 조회 응답이 비어 있습니다.");
        }
        return response.Data;
    }

    /// <summary>
    /// 가입 승인. 부서를 변경하지 않으면 departmentId 는 null 로 호출 → 빈 본문 전송.
    /// PATCH /api/v1/admin/users/{user_id}/approve
    /// </summary>
    public Task ApproveUserAsync(
        string userId,
        string? departmentId,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(userId))
        {
            throw new ArgumentException("userId is required.", nameof(userId));
        }

        string path = $"/api/v1/admin/users/{userId}/approve";

        ApproveUserRequestDto body = new() { DepartmentId = departmentId };
        return _apiClient.PatchJsonAsync<ApproveUserRequestDto, object>(path, body, cancellationToken);
    }

    /// <summary>
    /// 가입 거절. 거절 사유는 받지 않으며 빈 본문으로 호출.
    /// PATCH /api/v1/admin/users/{user_id}/reject
    /// </summary>
    public Task RejectUserAsync(string userId, CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(userId))
        {
            throw new ArgumentException("userId is required.", nameof(userId));
        }

        string path = $"/api/v1/admin/users/{userId}/reject";

        // 빈 객체 본문. 서버가 본문을 무시해도 안전.
        return _apiClient.PatchJsonAsync<object, object>(path, new { }, cancellationToken);
    }

    /// <summary>
    /// 전체 사용자 목록(필터/검색 가능). 구성원 관리 화면 우측 테이블에 사용한다.
    /// GET /api/v1/admin/users?department_id=&amp;role=&amp;status=&amp;q=&amp;skip=&amp;limit=
    /// 모든 필터는 선택값이며 빈 값이면 쿼리에서 생략한다.
    /// </summary>
    public async Task<(IReadOnlyList<UserMeDataDto> Items, int Total)> GetUsersAsync(
        string? departmentId,
        string? role,
        string? status,
        string? query,
        int skip,
        int limit,
        CancellationToken cancellationToken)
    {
        if (skip < 0)
        {
            throw new ArgumentOutOfRangeException(nameof(skip), "skip must be >= 0.");
        }

        if (limit < 1)
        {
            throw new ArgumentOutOfRangeException(nameof(limit), "limit must be >= 1.");
        }

        List<string> parts = new()
        {
            $"skip={skip}",
            $"limit={limit}"
        };
        if (!string.IsNullOrWhiteSpace(departmentId))
        {
            parts.Add($"department_id={Uri.EscapeDataString(departmentId)}");
        }
        // UserRole enum value 는 소문자, UserStatus enum value 는 대문자다.
        string? roleValue = NormalizeRoleApiValue(role);
        if (!string.IsNullOrWhiteSpace(roleValue))
        {
            parts.Add($"role={Uri.EscapeDataString(roleValue)}");
        }
        string? statusValue = NormalizeStatusApiValue(status);
        if (!string.IsNullOrWhiteSpace(statusValue))
        {
            parts.Add($"status={Uri.EscapeDataString(statusValue)}");
        }
        if (!string.IsNullOrWhiteSpace(query))
        {
            parts.Add($"q={Uri.EscapeDataString(query)}");
        }

        string path = "/api/v1/admin/users?" + string.Join("&", parts);

        AdminUserListResponseDto response = await _apiClient.GetAsync<AdminUserListResponseDto>(
            path,
            cancellationToken);

        IReadOnlyList<UserMeDataDto> items = response.Data?.Items ?? new List<UserMeDataDto>();
        int total = response.Data?.Total ?? items.Count;
        return (items, total);
    }

    /// <summary>
    /// 사용자 정보(부서/권한/상태) 부분 갱신.
    /// PATCH /api/v1/admin/users/{user_id}
    /// 변경하려는 필드만 non-null 로 전달하면 된다(나머지는 직렬화에서 제외).
    /// </summary>
    public async Task<UserMeDataDto> UpdateUserAsync(
        string userId,
        string? departmentId,
        string? role,
        string? status,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(userId))
        {
            throw new ArgumentException("userId is required.", nameof(userId));
        }

        // UserRole enum value 는 소문자, UserStatus enum value 는 대문자다.
        UpdateAdminUserRequestDto body = new()
        {
            DepartmentId = string.IsNullOrWhiteSpace(departmentId) ? null : departmentId,
            Role = NormalizeRoleApiValue(role),
            Status = NormalizeStatusApiValue(status),
        };

        string path = $"/api/v1/admin/users/{userId}";
        UpdateAdminUserResponseDto response =
            await _apiClient.PatchJsonAsync<UpdateAdminUserRequestDto, UpdateAdminUserResponseDto>(
                path,
                body,
                cancellationToken);

        if (response.Data is null)
        {
            throw new InvalidOperationException("사용자 갱신 응답이 비어 있습니다.");
        }
        return response.Data;
    }

    /// <summary>
    /// 사용자 삭제(soft delete + PII 스크럽).
    /// DELETE /api/v1/admin/users/{user_id}
    /// 자기 자신/관리자/이미 삭제됨 등 비즈니스 에러는 ApiException 으로 호출자에서 분기.
    /// </summary>
    public Task DeleteUserAsync(string userId, CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(userId))
        {
            throw new ArgumentException("userId is required.", nameof(userId));
        }

        string path = $"/api/v1/admin/users/{Uri.EscapeDataString(userId.Trim())}";
        return _apiClient.DeleteAsync(path, cancellationToken);
    }

    private static string? NormalizeRoleApiValue(string? role)
    {
        return string.IsNullOrWhiteSpace(role)
            ? null
            : role.Trim().ToLowerInvariant();
    }

    private static string? NormalizeStatusApiValue(string? status)
    {
        if (string.IsNullOrWhiteSpace(status))
        {
            return null;
        }

        string value = status.Trim().ToUpperInvariant();
        if (string.Equals(value, "INACTIVE", StringComparison.OrdinalIgnoreCase))
        {
            return "DELETED";
        }

        return value is "PENDING" or "ACTIVE" or "REJECTED" or "DELETED"
            ? value
            : null;
    }
}
