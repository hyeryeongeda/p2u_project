using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Users;

public interface IUserDirectoryService
{
    Task<IReadOnlyList<UserDirectoryItem>> GetShareCandidatesAsync(
        string departmentId,
        string? departmentName,
        string? drawingId,
        string? keyword,
        CancellationToken cancellationToken);
}
