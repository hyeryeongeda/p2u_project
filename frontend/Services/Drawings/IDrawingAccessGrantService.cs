using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Drawings;

public interface IDrawingAccessGrantService
{
    bool SupportsMutations { get; }

    Task<IReadOnlyList<DrawingAccessGrantItem>> GetDrawingGrantsAsync(
        string drawingId,
        CancellationToken cancellationToken);

    Task<DrawingAccessGrantItem> CreateGrantAsync(
        string drawingId,
        string granteeUserId,
        int? durationDays,
        CancellationToken cancellationToken);

    Task RevokeGrantAsync(string grantId, CancellationToken cancellationToken);
}
