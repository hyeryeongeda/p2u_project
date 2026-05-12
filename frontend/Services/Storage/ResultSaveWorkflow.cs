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

        // 1회성 실패 시뮬레이션 토글은 읽으면서 false 로 비운다.
        bool simulateFailure = session.Save.ConsumeFailureSimulation();

        // SaveState 의 BeginSave 가 IsSaving=true / SaveResult=null 을 atomic 으로 세팅.
        session.Save.BeginSave();
        session.Notifications.SetStatus("서버 자동 저장 상태를 확인하고 있습니다.");
        session.Notifications.ClearError();
        session.Notifications.ClearConfirmation();

        try
        {
            SaveResult saveResult = await resultStorageService.SaveAsync(
                session,
                simulateFailure,
                cancellationToken);

            if (saveResult.IsSuccess)
            {
                // CompleteSave 가 SaveResult/IsSaving=false/HasUnsavedChanges=false 를 한 번에 세팅.
                session.Save.CompleteSave(saveResult);
                session.Notifications.SetStatus("서버 자동 저장 상태 확인이 완료되었습니다.");
                session.Notifications.SetConfirmation(saveResult.Message);
                session.Notifications.ClearError();
                return;
            }

            // FailSave 는 SaveResult/IsSaving=false 만 세팅하고 HasUnsavedChanges 는 유지.
            session.Save.FailSave(saveResult);
            session.Notifications.SetStatus("서버 자동 저장 상태를 확인하지 못했습니다.");
            session.Notifications.SetError(saveResult.Message);
        }
        catch (Exception ex)
        {
            Debug.WriteLine($"[ResultSaveWorkflow] Auto-save status check failed: {ex}");
            // 예외가 떴을 때도 SaveResult 슬롯은 실패 정보로 채워 UI 가 일관된 상태를 받게 한다.
            session.Save.FailSave(new SaveResult
            {
                IsSuccess = false,
                Message = "잠시 후 다시 시도하거나 결과 목록에서 도면을 다시 열어 주세요."
            });
            session.Notifications.SetStatus("서버 자동 저장 상태를 확인하지 못했습니다.");
            session.Notifications.SetError("잠시 후 다시 시도하거나 결과 목록에서 도면을 다시 열어 주세요.");
        }
        // 별도 finally 는 필요 없음: CompleteSave/FailSave 모두 IsSaving=false 를 보장한다.
    }

    private static bool ValidateSaveRequest(AppSession session)
    {
        if (session.Analysis.AnalysisResult is null)
        {
            // 저장 시도 자체가 없으니 저장 상태 슬롯은 깨끗하게 리셋한다.
            session.Save.Reset();
            session.Notifications.SetStatus("확인할 분석 결과가 없습니다.");
            session.Notifications.SetError("다시 업로드 후 분석을 진행해 주세요.");
            session.Notifications.ClearConfirmation();
            return false;
        }

        if (string.IsNullOrWhiteSpace(session.Analysis.AnalysisResult.DrawingId))
        {
            session.Save.Reset();
            session.Notifications.SetStatus("서버 자동 저장 상태를 확인할 수 없습니다.");
            session.Notifications.SetError("결과 목록 참조가 없어 자동 저장 여부를 확인할 수 없습니다. 결과 목록에서 다시 진입해 주세요.");
            session.Notifications.ClearConfirmation();
            return false;
        }

        return true;
    }
}
