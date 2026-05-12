using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Users;

public sealed class MockUserDirectoryService : IUserDirectoryService
{
    private static readonly UserDirectoryItem[] s_items =
    {
        new()
        {
            UserId = "11111111-1111-1111-1111-111111111111",
            Name = "김민수",
            Email = "minsu.kim@ssafy.com",
            DepartmentId = "mock-dept-fe",
            DepartmentName = "FE팀",
            Role = "engineer"
        },
        new()
        {
            UserId = "22222222-2222-2222-2222-222222222222",
            Name = "이서연",
            Email = "seoyeon.lee@ssafy.com",
            DepartmentId = "mock-dept-fe",
            DepartmentName = "FE팀",
            Role = "engineer"
        },
        new()
        {
            UserId = "33333333-3333-3333-3333-333333333333",
            Name = "박지훈",
            Email = "jihoon.park@ssafy.com",
            DepartmentId = "mock-dept-fe",
            DepartmentName = "FE팀",
            Role = "manager"
        }
    };

    public Task<IReadOnlyList<UserDirectoryItem>> GetShareCandidatesAsync(
        string departmentId,
        string? departmentName,
        string? drawingId,
        string? keyword,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();

        string trimmedDepartmentId = departmentId.Trim();
        string trimmedKeyword = keyword?.Trim() ?? string.Empty;
        IEnumerable<UserDirectoryItem> query = s_items
            .Where(item => string.Equals(item.DepartmentId, trimmedDepartmentId, StringComparison.OrdinalIgnoreCase));

        if (!string.IsNullOrWhiteSpace(trimmedKeyword))
        {
            query = query.Where(item =>
                item.Name.Contains(trimmedKeyword, StringComparison.OrdinalIgnoreCase)
                || item.Email.Contains(trimmedKeyword, StringComparison.OrdinalIgnoreCase));
        }

        IReadOnlyList<UserDirectoryItem> result = query.ToArray();
        return Task.FromResult(result);
    }
}
