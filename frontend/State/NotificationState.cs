using frontend.Core;

namespace frontend.State;

/// <summary>
/// 사용자에게 보여 줄 알림/메시지 도메인 슬라이스.
///
/// 보유 상태
///   • StatusMessage / ErrorMessage / ConfirmationMessage — 화면 하단 또는 인라인 안내 텍스트
///   • PendingCompletionToast — 백그라운드 분석 완료 시 HomeView 에 1회 띄울 토스트 스냅샷
///
/// 외부 mutation 은 본 클래스의 action 메서드(SetStatus / SetError / SetConfirmation / Clear* / PushCompletionToast / ConsumeCompletionToast) 를 통해 일어난다.
/// </summary>
public sealed class NotificationState : ObservableObject
{
    private string _statusMessage = "작업을 시작할 준비가 되었습니다.";
    private string _errorMessage = string.Empty;
    private string _confirmationMessage = string.Empty;
    private CompletionToastInfo? _pendingCompletionToast;

    public string StatusMessage
    {
        get => _statusMessage;
        private set => SetProperty(ref _statusMessage, value);
    }

    public string ErrorMessage
    {
        get => _errorMessage;
        private set => SetProperty(ref _errorMessage, value);
    }

    public string ConfirmationMessage
    {
        get => _confirmationMessage;
        private set => SetProperty(ref _confirmationMessage, value);
    }

    /// <summary>
    /// 백그라운드 분석이 완료된 직후 HomeView 가 띄워야 할 토스트 정보.
    /// AnalysisRunner 가 작업 완료 시점에 세팅하고, HomeViewModel 이 활성화될 때 1회 소비한 뒤 null 로 비운다.
    /// </summary>
    public CompletionToastInfo? PendingCompletionToast
    {
        get => _pendingCompletionToast;
        private set => SetProperty(ref _pendingCompletionToast, value);
    }

    // ============ Actions ============

    public void SetStatus(string message) => StatusMessage = message;
    public void SetError(string message) => ErrorMessage = message;
    public void SetConfirmation(string message) => ConfirmationMessage = message;

    public void ClearStatus() => StatusMessage = string.Empty;
    public void ClearError() => ErrorMessage = string.Empty;
    public void ClearConfirmation() => ConfirmationMessage = string.Empty;

    /// <summary>오류/확인 메시지를 모두 비운다(상태 메시지는 호출자가 별도 세팅).</summary>
    public void ClearTransient()
    {
        ErrorMessage = string.Empty;
        ConfirmationMessage = string.Empty;
    }

    public void PushCompletionToast(CompletionToastInfo info) => PendingCompletionToast = info;

    /// <summary>HomeView 가 활성화될 때 1회 읽고 비운다.</summary>
    public CompletionToastInfo? ConsumeCompletionToast()
    {
        CompletionToastInfo? value = _pendingCompletionToast;
        PendingCompletionToast = null;
        return value;
    }
}
