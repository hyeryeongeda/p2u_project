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
        AnalysisResult analysisResult = session.Analysis.AnalysisResult!;

        await Task.Delay(900, cancellationToken);

        if (simulateFailure)
        {
            return new SaveResult
            {
                IsSuccess = false,
                Message = "서버 자동 저장 상태를 확인하지 못했습니다. 잠시 후 다시 시도해 주세요."
            };
        }

        string reference = $"mock:{analysisResult.DrawingId}";
        string targetName = FirstNotEmpty(
                session.Workflow.CurrentDrawingItem?.Title,
                session.Workflow.SelectedDrawingFile?.FileName,
                analysisResult.DrawingId)
            ?? analysisResult.DrawingId;

        return new SaveResult
        {
            IsSuccess = true,
            Message = $"{targetName} 결과는 로컬 목업 저장소에 자동 저장된 것으로 표시됩니다.",
            SavedAt = DateTimeOffset.Now,
            StorageReference = reference
        };
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }
}
