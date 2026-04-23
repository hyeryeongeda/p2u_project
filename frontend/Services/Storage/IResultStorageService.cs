using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.State;

namespace frontend.Services.Storage;

public interface IResultStorageService
{
    Task<SaveResult> SaveAsync(AppSession session, bool simulateFailure, CancellationToken cancellationToken);
}
