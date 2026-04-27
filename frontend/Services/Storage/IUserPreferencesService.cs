using frontend.Models;

namespace frontend.Services.Storage;

/// <summary>
/// 사용자 환경설정의 영속 저장소 추상화.
/// 현재 구현은 로컬 JSON 파일이지만, 클라우드 동기화 등이 추가되면 같은 인터페이스로 갈아끼울 수 있도록 분리.
/// </summary>
public interface IUserPreferencesService
{
    /// <summary>
    /// 저장된 환경설정을 불러온다. 파일이 없거나 읽기 실패 시 기본값(빈 설정) 을 돌려준다.
    /// </summary>
    UserPreferences Load();

    /// <summary>환경설정을 영속화. 실패해도 예외를 전파하지 않음(best-effort).</summary>
    void Save(UserPreferences preferences);
}
