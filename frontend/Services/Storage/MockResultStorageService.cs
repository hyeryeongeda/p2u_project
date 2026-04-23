using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.State;

namespace frontend.Services.Storage;

public class MockResultStorageService : IResultStorageService
{
    public async Task<SaveResult> SaveAsync(AppSession session, bool simulateFailure, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(session);

        if (session.SelectedDrawingFile is null || session.AnalysisResult is null)
        {
            return new SaveResult
            {
                IsSuccess = false,
                Message = "저장할 도면 또는 분석 결과가 없습니다."
            };
        }

        await Task.Delay(900, cancellationToken);

        if (simulateFailure)
        {
            return new SaveResult
            {
                IsSuccess = false,
                Message = "MockResultStorageService에서 실패 시뮬레이션이 활성화되어 저장을 완료하지 못했습니다."
            };
        }

        string reference = $"mock-{Guid.NewGuid():N}"[..13];

        return new SaveResult
        {
            IsSuccess = true,
            Message = $"{session.SelectedDrawingFile.FileName} 결과를 임시 저장소에 저장했습니다.",
            SavedAt = DateTimeOffset.Now,
            StorageReference = reference
        };
    }
}
