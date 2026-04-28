using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.State;

namespace frontend.Services.Storage;

public sealed class UnsupportedApiResultStorageService : IResultStorageService
{
    public Task<SaveResult> SaveAsync(AppSession session, bool simulateFailure, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(session);

        return Task.FromResult(new SaveResult
        {
            IsSuccess = false,
            Message = "실 API 모드에서는 분석 완료 시 결과가 서버에 자동 저장되지만, 사용자 저장 요청용 별도 endpoint가 현재 백엔드에 정의되어 있지 않아 추가 저장 요청을 보내지 않았습니다."
        });
    }
}
