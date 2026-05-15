using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace frontend.Services.Analysis;

/// <summary>
/// 실제 API 없이 동작하는 테스트용 엔진 카탈로그.
/// UploadViewModel 의 폴백 목록과 동일한 데이터를 반환한다.
/// </summary>
public sealed class MockAnalysisEngineCatalog : IAnalysisEngineCatalog
{
    private static readonly IReadOnlyList<AnalysisEngineDescriptor> MockEngines =
    [
        new("yh",  ["PDF", "DWG", "DXF"], IsDefault: true,  IsAvailable: true,  UnavailableReason: null,        IsFallback: false),
        new("pid", ["DWG", "DXF"],         IsDefault: false, IsAvailable: false, UnavailableReason: "weight 없음", IsFallback: false),
        new("v22", ["DWG", "DXF"],         IsDefault: false, IsAvailable: false, UnavailableReason: "weight 없음", IsFallback: false),
        new("v23", ["DWG", "DXF"],         IsDefault: false, IsAvailable: false, UnavailableReason: "weight 없음", IsFallback: false),
    ];

    public Task<IReadOnlyList<AnalysisEngineDescriptor>> GetAnalysisEnginesAsync(
        CancellationToken cancellationToken = default)
    {
        return Task.FromResult(MockEngines);
    }
}
