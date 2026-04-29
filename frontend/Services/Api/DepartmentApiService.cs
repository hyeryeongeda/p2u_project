using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Services.Api.Dtos;

namespace frontend.Services.Api;

/// <summary>
/// 부서 관리 전용 클라이언트. 어드민 영역에서 부서를 추가/삭제할 때 사용한다.
/// 목록 조회는 회원가입 폼에서도 쓰여 <see cref="AuthApiService.GetDepartmentsAsync"/> 에 그대로 둔다.
/// 백엔드 라우터: /api/v1/departments (POST, DELETE 는 admin 권한 필요).
/// </summary>
public sealed class DepartmentApiService
{
    private readonly ApiClient _apiClient;

    public DepartmentApiService(ApiClient apiClient)
    {
        _apiClient = apiClient ?? throw new ArgumentNullException(nameof(apiClient));
    }

    /// <summary>
    /// 새 부서 추가. POST /api/v1/departments
    /// 응답으로 새로 생성된 부서가 그대로 돌아오므로, 호출자는 받은 DepartmentDto 를
    /// 좌측 부서 목록에 즉시 끼워 넣어 재조회 비용을 아낄 수 있다.
    /// </summary>
    public async Task<DepartmentDto> CreateDepartmentAsync(
        string name,
        string? code,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(name))
        {
            throw new ArgumentException("name is required.", nameof(name));
        }

        CreateDepartmentRequestDto body = new()
        {
            Name = name.Trim(),
            Code = string.IsNullOrWhiteSpace(code) ? null : code.Trim()
        };

        CreateDepartmentResponseDto response =
            await _apiClient.PostJsonAsync<CreateDepartmentRequestDto, CreateDepartmentResponseDto>(
                "/api/v1/departments",
                body,
                cancellationToken);

        if (response.Data is null || string.IsNullOrWhiteSpace(response.Data.Id))
        {
            throw new InvalidOperationException("부서 생성 응답에 식별자가 비어 있습니다.");
        }
        return response.Data;
    }

    /// <summary>
    /// 부서 삭제. DELETE /api/v1/departments/{department_id}
    /// 부서에 속한 사용자가 남아있으면 백엔드가 409 또는 422 를 돌려줄 수 있으니
    /// 호출자는 ApiException 으로 에러 메시지를 분기한다.
    /// </summary>
    public Task DeleteDepartmentAsync(string departmentId, CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(departmentId))
        {
            throw new ArgumentException("departmentId is required.", nameof(departmentId));
        }

        string path = $"/api/v1/departments/{departmentId}";
        return _apiClient.DeleteAsync(path, cancellationToken);
    }
}
