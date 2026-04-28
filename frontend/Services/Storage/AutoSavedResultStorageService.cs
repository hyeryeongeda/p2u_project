using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.State;

namespace frontend.Services.Storage;

public sealed class AutoSavedResultStorageService : IResultStorageService
{
    public Task<SaveResult> SaveAsync(AppSession session, bool simulateFailure, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(session);

        return Task.FromResult(new SaveResult
        {
            IsSuccess = false,
            Message = "실 API 모드에서는 분석 결과가 자동으로 저장되며, 별도의 수동 저장 기능은 지원되지 않습니다."
        });
    }
}
