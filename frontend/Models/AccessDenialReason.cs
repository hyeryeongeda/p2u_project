namespace frontend.Models;

/// <summary>
/// 도면 접근이 거부된 사유. ResultReviewView 등에서 권한 안내 팝업의 분기에 사용된다.
/// </summary>
public enum AccessDenialReason
{
    /// <summary>접근 가능한 상태. 팝업을 표시하지 않는다.</summary>
    None,

    /// <summary>도면 자체에 대한 가시성 권한이 없음 (HTTP 403).</summary>
    NoPermission,

    /// <summary>토큰이 없거나 만료되어 인증이 무효화된 상태 (HTTP 401).</summary>
    Expired
}
