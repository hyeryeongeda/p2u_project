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

    Task<IReadOnlyList<DrawingAccessGrantItem>> GetIncomingGrantRequestsAsync(
        CancellationToken cancellationToken);

    Task<IReadOnlyList<DrawingAccessGrantItem>> GetOutgoingGrantRequestsAsync(
        CancellationToken cancellationToken);

    Task<IReadOnlyList<DrawingAccessGrantItem>> CreateGrantAsync(
        string drawingId,
        string granteeUserId,
        int? durationDays,
        CancellationToken cancellationToken);

    Task<DrawingAccessGrantItem> ApproveGrantAsync(
        string grantId,
        CancellationToken cancellationToken);

    Task<DrawingAccessGrantItem> RejectGrantAsync(
        string grantId,
        string? reason,
        CancellationToken cancellationToken);

    Task RevokeGrantAsync(string grantId, CancellationToken cancellationToken);
}
