using System;

namespace frontend.State;

/// <summary>
/// role 식별을 위한 저수준 헬퍼.
///
/// 권한 분기(누가 무엇을 할 수 있는가) 는 본 클래스에서 직접 다루지 않고
/// <see cref="UserPermissions.FromRole"/> 가 capability 매트릭스를 만들어 준다.
/// 본 클래스가 노출하는 것은 role 의 "정체성" 확인뿐이다.
/// </summary>
public static class UserRolePolicy
{
    public const string Admin = "ADMIN";
    public const string Manager = "MANAGER";
    public const string Engineer = "ENGINEER";

    public static bool IsAdmin(string? role)
    {
        return EqualsRole(role, Admin);
    }

    public static bool IsManager(string? role)
    {
        return EqualsRole(role, Manager);
    }

    public static bool IsEngineer(string? role)
    {
        return EqualsRole(role, Engineer);
    }

    private static bool EqualsRole(string? role, string expected)
    {
        return !string.IsNullOrWhiteSpace(role)
            && string.Equals(role.Trim(), expected, StringComparison.OrdinalIgnoreCase);
    }
}
