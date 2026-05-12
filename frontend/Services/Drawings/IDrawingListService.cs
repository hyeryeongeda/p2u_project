using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Drawings;

/// <summary>
/// 대시보드 도면 목록 데이터 소스.
/// 현재는 로컬 mock 구현이지만, 백엔드 도면 목록 API가 추가되면 같은 인터페이스로 갈아끼울 수 있다.
/// </summary>
public interface IDrawingListService
{
    Task<IReadOnlyList<DrawingListItem>> GetDrawingsAsync(DrawingScope scope, CancellationToken cancellationToken);

    Task<DrawingStatusSnapshot?> GetDrawingStatusAsync(string drawingId, CancellationToken cancellationToken);

    Task DeleteDrawingAsync(string drawingId, CancellationToken cancellationToken);
}
