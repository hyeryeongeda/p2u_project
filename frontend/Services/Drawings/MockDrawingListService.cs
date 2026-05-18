using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Drawings;

/// <summary>
/// Assets/MockScenes/Dashboard JSON 파일을 도면 목록으로 노출하는 mock 구현.
/// 정렬 기능을 시연할 수 있도록 등록/수정 일자는 각 파일별로 다르게 부여한다.
/// </summary>
public sealed class MockDrawingListService : IDrawingListService
{
    private static readonly HashSet<string> s_deletedIds = new(StringComparer.OrdinalIgnoreCase);

    // Only Dashboard entries in this seed are shown on Home. Fixtures remain manual PID_MOCK_SCENE inputs.
    /// <summary>
    /// 각 mock scene 파일에 대응하는 도면 메타데이터.
    /// 등록일/수정일은 정렬 기능 시연을 위해 의도적으로 분산된 값으로 지정.
    /// </summary>
    private static readonly DrawingListItem[] s_seed =
    {
        new()
        {
            Id = "DR-2026-001",
            Title = "Plant Distribution (High Density)",
            SceneFileName = "Dashboard/plant-distribution-high-density-scene",
            OwnerName = "김혜령",
            DepartmentName = "FE팀",
            Scope = DrawingScope.Mine,
            CreatedAt = new DateTime(2026, 4, 24, 14, 32, 0),
            ModifiedAt = new DateTime(2026, 4, 25, 9, 10, 0),
            AnalysisModelKey = "default"
        },
        new()
        {
            Id = "DR-2026-002",
            Title = "Branch Manifold (Mid)",
            SceneFileName = "Dashboard/branch-manifold-mid-scene",
            OwnerName = "박민수",
            DepartmentName = "FE팀",
            Scope = DrawingScope.Department,
            CreatedAt = new DateTime(2026, 4, 18, 11, 5, 0),
            ModifiedAt = new DateTime(2026, 4, 22, 16, 40, 0),
            AnalysisModelKey = "yh"
        },
        new()
        {
            Id = "DR-2026-003",
            Title = "Asset Fallback Scene",
            SceneFileName = "Dashboard/asset-fallback-scene",
            OwnerName = string.Empty,
            DepartmentName = "FE팀",
            Scope = DrawingScope.Mine,
            CreatedAt = new DateTime(2026, 4, 10, 8, 45, 0),
            ModifiedAt = new DateTime(2026, 4, 23, 12, 15, 0),
            AnalysisModelKey = "v22"
        },
        new()
        {
            Id = "DR-2026-004",
            Title = "Response Layout Showcase",
            SceneFileName = "Dashboard/response-layout-showcase",
            OwnerName = "이서연",
            DepartmentName = "QA팀",
            Scope = DrawingScope.Department,
            CreatedAt = new DateTime(2026, 3, 28, 17, 20, 0),
            ModifiedAt = new DateTime(2026, 4, 5, 10, 5, 0),
            AnalysisModelKey = "pid"
        },
        new()
        {
            Id = "DR-2026-005",
            Title = "DXF3 Graph Total 2026-04-30",
            SceneFileName = "Dashboard/dxf3_graph_total_2026_04_30",
            OwnerName = "최지훈",
            DepartmentName = "FE팀",
            Scope = DrawingScope.Mine,
            CreatedAt = new DateTime(2026, 4, 30, 15, 55, 0),
            ModifiedAt = new DateTime(2026, 4, 30, 18, 5, 0),
            AnalysisModelKey = "unknown"
        }
    };

    public Task<IReadOnlyList<DrawingListItem>> GetDrawingsAsync(DrawingScope scope, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();

        // 실제 mock JSON 파일이 출력 디렉터리에 함께 배포되어 있는 항목만 반환.
        // (배포 누락된 항목은 목록에서 제외하여 클릭 시 깨지지 않도록 한다.)
        string sceneDir = Path.Combine(AppContext.BaseDirectory, "Assets", "MockScenes");

        IReadOnlyList<DrawingListItem> items = s_seed
            .Where(item => Directory.Exists(sceneDir)
                && File.Exists(Path.Combine(sceneDir, item.SceneFileName + ".json")))
            .Where(item => item.Scope == scope)
            .Where(item => !s_deletedIds.Contains(item.Id))
            .ToArray();

        // 출력 디렉터리에 mock 파일을 못 찾는 환경(예: 단위 테스트)에서도
        // 화면이 비지 않도록 fallback 으로 seed 자체를 돌려준다.
        if (items.Count == 0)
        {
            items = s_seed
                .Where(item => item.Scope == scope)
                .Where(item => !s_deletedIds.Contains(item.Id))
                .ToArray();
        }

        return Task.FromResult(items);
    }

    public Task DeleteDrawingAsync(string drawingId, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();

        if (!string.IsNullOrWhiteSpace(drawingId))
        {
            s_deletedIds.Add(drawingId.Trim());
        }

        return Task.CompletedTask;
    }

    public Task<DrawingStatusSnapshot?> GetDrawingStatusAsync(string drawingId, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        return Task.FromResult<DrawingStatusSnapshot?>(null);
    }
}
