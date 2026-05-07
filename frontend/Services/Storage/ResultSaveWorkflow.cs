using System;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.State;

namespace frontend.Services.Storage;

public static class ResultSaveWorkflow
{
    public static async Task ExecuteAsync(
        AppSession session,
        IResultStorageService resultStorageService,
        CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(session);
        ArgumentNullException.ThrowIfNull(resultStorageService);

        if (!ValidateSaveRequest(session))
        {
            return;
        }

        bool simulateFailure = session.SimulateNextSaveFailure;
        session.SimulateNextSaveFailure = false;
        session.IsSaving = true;
        session.StatusMessage = "서버 자동 저장 상태를 확인하고 있습니다.";
        session.ErrorMessage = string.Empty;
        session.ConfirmationMessage = string.Empty;

        try
        {
            SaveResult saveResult = await resultStorageService.SaveAsync(
                session,
                simulateFailure,
                cancellationToken);

            session.SaveResult = saveResult;

            if (saveResult.IsSuccess)
            {
                session.HasUnsavedChanges = false;
                session.StatusMessage = "서버 자동 저장 상태 확인이 완료되었습니다.";
                session.ConfirmationMessage = saveResult.Message;
                session.ErrorMessage = string.Empty;
                return;
            }

            session.StatusMessage = "서버 자동 저장 상태를 확인하지 못했습니다.";
            session.ErrorMessage = saveResult.Message;
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultSaveWorkflow] Auto-save status check failed: {ex}");
            session.SaveResult = null;
            session.StatusMessage = "서버 자동 저장 상태를 확인하지 못했습니다.";
            session.ErrorMessage = "잠시 후 다시 시도하거나 결과 목록에서 도면을 다시 열어 주세요.";
        }
        finally
        {
            session.IsSaving = false;
        }
    }

    private static bool ValidateSaveRequest(AppSession session)
    {
        if (session.AnalysisResult is null)
        {
            session.SaveResult = null;
            session.StatusMessage = "확인할 분석 결과가 없습니다.";
            session.ErrorMessage = "다시 업로드 후 분석을 진행해 주세요.";
            session.ConfirmationMessage = string.Empty;
            return false;
        }

        if (string.IsNullOrWhiteSpace(session.AnalysisResult.DrawingId))
        {
            session.SaveResult = null;
            session.StatusMessage = "서버 자동 저장 상태를 확인할 수 없습니다.";
            session.ErrorMessage = "결과 목록 참조가 없어 자동 저장 여부를 확인할 수 없습니다. 결과 목록에서 다시 진입해 주세요.";
            session.ConfirmationMessage = string.Empty;
            return false;
        }

        return true;
    }
}
