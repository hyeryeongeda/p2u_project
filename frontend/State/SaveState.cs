using frontend.Core;
using frontend.Models;

namespace frontend.State;

/// <summary>
/// 저장/변경 추적 도메인 슬라이스.
///
/// 보유 상태
///   • IsSaving — 저장 in-flight 여부
///   • SaveResult — 마지막 저장 결과
///   • HasUnsavedChanges — 결과 화면 등에서 미저장 변경이 있는지
///   • SimulateNextSaveFailure — 디버그용 1회성 실패 시뮬레이션 토글
///
/// 외부 mutation 은 본 클래스의 action 메서드(BeginSave / CompleteSave / FailSave / MarkUnsaved / ClearUnsaved / Reset) 를 통해 일어난다.
/// </summary>
public sealed class SaveState : ObservableObject
{
    private bool _isSaving;
    private SaveResult? _saveResult;
    private bool _hasUnsavedChanges;
    private bool _simulateNextSaveFailure;

    public bool IsSaving
    {
        get => _isSaving;
        private set => SetProperty(ref _isSaving, value);
    }

    public SaveResult? SaveResult
    {
        get => _saveResult;
        private set => SetProperty(ref _saveResult, value);
    }

    public bool HasUnsavedChanges
    {
        get => _hasUnsavedChanges;
        private set => SetProperty(ref _hasUnsavedChanges, value);
    }

    public bool SimulateNextSaveFailure
    {
        get => _simulateNextSaveFailure;
        set => SetProperty(ref _simulateNextSaveFailure, value);
    }

    // ============ Actions ============

    public void BeginSave()
    {
        IsSaving = true;
        SaveResult = null;
    }

    public void CompleteSave(SaveResult result)
    {
        SaveResult = result;
        IsSaving = false;
        HasUnsavedChanges = false;
    }

    public void FailSave(SaveResult result)
    {
        SaveResult = result;
        IsSaving = false;
    }

    public void MarkUnsaved() => HasUnsavedChanges = true;
    public void ClearUnsaved() => HasUnsavedChanges = false;

    /// <summary>새 워크플로우 진입 시 모든 저장 상태를 초기화.</summary>
    public void Reset()
    {
        IsSaving = false;
        SaveResult = null;
        HasUnsavedChanges = false;
    }

    public bool ConsumeFailureSimulation()
    {
        bool value = _simulateNextSaveFailure;
        SimulateNextSaveFailure = false;
        return value;
    }
}
