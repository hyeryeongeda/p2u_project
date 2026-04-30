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
        session.StatusMessage = "저장 상태를 확인하고 있습니다.";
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
                session.StatusMessage = "저장 상태 확인이 완료되었습니다.";
                session.ConfirmationMessage = saveResult.Message;
                session.ErrorMessage = string.Empty;
                return;
            }

            session.StatusMessage = "저장 상태를 확인하지 못했습니다.";
            session.ErrorMessage = saveResult.Message;
        }
        catch (Exception ex)
        {
            session.SaveResult = null;
            session.StatusMessage = "저장 상태를 확인하지 못했습니다.";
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
            session.ErrorMessage = "분석 결과가 준비되면 서버 자동 저장 상태를 확인할 수 있습니다.";
            session.ConfirmationMessage = string.Empty;
            return false;
        }

        if (string.IsNullOrWhiteSpace(session.AnalysisResult.DrawingId))
        {
            session.SaveResult = null;
            session.StatusMessage = "서버 자동 저장 상태를 확인할 수 없습니다.";
            session.ErrorMessage = "drawingId가 없어 결과 목록 참조를 확인할 수 없습니다.";
            session.ConfirmationMessage = string.Empty;
            return false;
        }

        return true;
    }
}
