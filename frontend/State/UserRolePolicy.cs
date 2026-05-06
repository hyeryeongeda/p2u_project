using System;

namespace frontend.State;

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

    public static bool CanManageDrawingAccess(string? role)
    {
        return IsAdmin(role) || IsManager(role);
    }

    public static bool CanViewAccessibleDrawings(string? role)
    {
        return IsAdmin(role) || IsManager(role) || IsEngineer(role);
    }

    public static bool CanViewDepartmentDrawings(string? role)
    {
        return CanViewAccessibleDrawings(role);
    }

    private static bool EqualsRole(string? role, string expected)
    {
        return !string.IsNullOrWhiteSpace(role)
            && string.Equals(role.Trim(), expected, StringComparison.OrdinalIgnoreCase);
    }
}
