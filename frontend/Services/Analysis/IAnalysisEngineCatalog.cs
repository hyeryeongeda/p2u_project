using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace frontend.Services.Analysis;

/// <summary>
/// 서버에서 사용 가능한 분석 엔진 목록을 조회하는 서비스.
/// UploadViewModel 이 분석 모델 드롭다운 항목을 채울 때 사용한다.
/// </summary>
public interface IAnalysisEngineCatalog
{
    /// <summary>
    /// 사용 가능한 분석 엔진 목록을 반환한다.
    /// 조회 실패 시 예외를 throw 하며, 호출부에서 폴백 목록으로 대체한다.
    /// </summary>
    Task<IReadOnlyList<AnalysisEngineDescriptor>> GetAnalysisEnginesAsync(
        CancellationToken cancellationToken = default);
}
