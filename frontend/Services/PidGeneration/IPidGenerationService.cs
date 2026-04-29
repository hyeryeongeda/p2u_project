using System.Threading;
using System.Threading.Tasks;

namespace frontend.Services.PidGeneration;

public interface IPidGenerationService
{
    Task<PidGenerationRequestResult> RequestGenerationAsync(
        string drawingId,
        CancellationToken cancellationToken);
}

public sealed class PidGenerationRequestResult
{
    public bool IsAccepted { get; init; }

    public string Message { get; init; } = string.Empty;

    public string? RequestId { get; init; }
}
