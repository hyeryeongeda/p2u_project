using System;
using System.Threading;
using System.Threading.Tasks;

namespace frontend.Services.PidGeneration;

public sealed class PendingApiContractPidGenerationService : IPidGenerationService
{
    public Task<PidGenerationRequestResult> RequestGenerationAsync(
        string drawingId,
        CancellationToken cancellationToken)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(drawingId);
        cancellationToken.ThrowIfCancellationRequested();

        // S14P31S306-246 will replace this boundary after the backend endpoint,
        // method, request body, and response contract are confirmed.
        throw new NotSupportedException("Pending API contract for P&ID generation request.");
    }
}
