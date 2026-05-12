using frontend.Models;

namespace frontend.State;

/// <summary>
/// 백그라운드 분석/UI 생성이 완료되었을 때 HomeView 우측 하단에 띄울 토스트의 입력값 스냅샷.
/// AnalysisRunner 가 완료 시점에 본 객체를 만들어 NotificationState.PendingCompletionToast 에 박아 두고,
/// HomeViewModel 이 활성 상태가 되는 시점에 한 번 소비한 뒤 비운다.
///
/// 토스트가 표시되기까지의 시간 동안 다른 분석이 시작되어 AppSession 의 다른 필드가 바뀌어도
/// 본 스냅샷에 영향을 주지 않도록 표시에 필요한 정보를 모두 자체적으로 담는다.
/// </summary>
public sealed record CompletionToastInfo(
    DrawingListItem Drawing,
    int SymbolCount,
    bool AutoSaved);
