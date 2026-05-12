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
            IsSuccess = true,
            Message = "분석 결과는 서버에 자동 저장되어 있습니다. 별도 저장 요청 없이 결과 목록에서 다시 확인할 수 있습니다.",
            SavedAt = DateTimeOffset.Now,
            StorageReference = string.IsNullOrWhiteSpace(session.Analysis.AnalysisResult?.DrawingId)
                ? "server:auto"
                : $"drawing:{session.Analysis.AnalysisResult.DrawingId}"
        });
    }
}
