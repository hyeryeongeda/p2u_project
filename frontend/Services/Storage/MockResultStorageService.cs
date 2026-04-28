using System;
using System.Linq;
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

        if (session.AnalysisResult is null)
        {
            return new SaveResult
            {
                IsSuccess = false,
                Message = "저장할 분석 결과가 없습니다."
            };
        }

        if (string.IsNullOrWhiteSpace(session.AnalysisResult.DrawingId))
        {
            return new SaveResult
            {
                IsSuccess = false,
                Message = "drawingId가 없어 mock 저장 요청을 처리할 수 없습니다."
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

        string reference = $"mock:{session.AnalysisResult.DrawingId}";
        string targetName = FirstNotEmpty(
                session.CurrentDrawingItem?.Title,
                session.SelectedDrawingFile?.FileName,
                session.AnalysisResult.DrawingId)
            ?? session.AnalysisResult.DrawingId;

        return new SaveResult
        {
            IsSuccess = true,
            Message = $"{targetName} 결과를 mock 저장소에 저장했습니다.",
            SavedAt = DateTimeOffset.Now,
            StorageReference = reference
        };
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }
}
