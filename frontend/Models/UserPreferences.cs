namespace frontend.Models;

/// <summary>
/// 사용자별로 영속화되는 클라이언트 환경설정.
/// 현재는 로그인 화면의 "이메일 저장" 한 가지만 다루지만, 추후 항목이 늘어나면 여기에 추가.
/// </summary>
public class UserPreferences
{
    /// <summary>로그인 화면의 "이메일 저장" 체크박스 상태.</summary>
    public bool RememberEmail { get; set; }

    /// <summary>저장된 이메일(체크박스가 켜진 상태에서 마지막으로 로그인한 이메일).</summary>
    public string? RememberedEmail { get; set; }
}
