namespace frontend.Models;

public sealed class UserDirectoryItem
{
    public string UserId { get; init; } = string.Empty;

    public string Name { get; init; } = string.Empty;

    public string Email { get; init; } = string.Empty;

    public string DepartmentId { get; init; } = string.Empty;

    public string DepartmentName { get; init; } = string.Empty;

    public string Role { get; init; } = string.Empty;
}
