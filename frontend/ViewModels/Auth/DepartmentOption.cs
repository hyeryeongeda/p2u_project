namespace frontend.ViewModels.Auth;

/// <summary>
/// 회원가입 부서 콤보박스에 바인딩되는 옵션 모델.
/// 화면에는 Name 만 노출하고(콤보박스의 DisplayMemberPath="Name"),
/// 제출 시 백엔드에 보낼 department_id(UUID) 는 Id 에 보관한다.
/// </summary>
public sealed class DepartmentOption
{
    public DepartmentOption(string id, string name, string? code)
    {
        Id = id;
        Name = name;
        Code = code;
    }

    /// <summary>부서 UUID. POST /auth/signup 의 department_id 에 그대로 사용.</summary>
    public string Id { get; }

    /// <summary>화면에 표시할 부서명.</summary>
    public string Name { get; }

    /// <summary>부서 코드(nullable). 현재 화면 표시에는 사용하지 않지만, 필요 시 보강 가능.</summary>
    public string? Code { get; }

    /// <summary>ComboBox 가 DisplayMemberPath 없이 바인딩되는 경우의 안전한 표시값.</summary>
    public override string ToString() => Name;
}
