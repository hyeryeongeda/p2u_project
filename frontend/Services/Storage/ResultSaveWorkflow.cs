using System;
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
        session.StatusMessage = "결과 저장을 진행하고 있습니다.";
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
                session.StatusMessage = "저장이 완료되었습니다.";
                session.ConfirmationMessage = saveResult.Message;
                session.ErrorMessage = string.Empty;
                return;
            }

            session.StatusMessage = "저장에 실패했습니다.";
            session.ErrorMessage = saveResult.Message;
        }
        catch (Exception ex)
        {
            session.SaveResult = null;
            session.StatusMessage = "저장에 실패했습니다.";
            session.ErrorMessage = ex.Message;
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
            session.StatusMessage = "저장할 분석 결과가 없습니다.";
            session.ErrorMessage = "분석 결과가 없어 저장 요청을 보낼 수 없습니다.";
            session.ConfirmationMessage = string.Empty;
            return false;
        }

        if (string.IsNullOrWhiteSpace(session.AnalysisResult.DrawingId))
        {
            session.SaveResult = null;
            session.StatusMessage = "저장 요청을 준비할 수 없습니다.";
            session.ErrorMessage = "drawingId가 없어 저장 요청을 보낼 수 없습니다.";
            session.ConfirmationMessage = string.Empty;
            return false;
        }

        return true;
    }
}
