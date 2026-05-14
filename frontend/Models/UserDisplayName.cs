using System;
using System.Linq;

namespace frontend.Models;

public static class UserDisplayName
{
    public const string UnknownUser = "\uC54C \uC218 \uC5C6\uB294 \uC0AC\uC6A9\uC790";

    public static string Resolve(
        string? displayName = null,
        string? name = null,
        string? username = null,
        string? email = null,
        string? departmentName = null,
        string? role = null,
        string? fallback = null)
    {
        string? humanName = FirstHumanText(displayName, name, username);
        if (humanName is not null)
        {
            return humanName;
        }

        string? emailDisplay = ResolveEmailDisplay(email);
        if (emailDisplay is not null)
        {
            return emailDisplay;
        }

        string departmentRole = JoinNonEmpty(" / ", departmentName, role);
        if (!string.IsNullOrWhiteSpace(departmentRole))
        {
            return departmentRole;
        }

        string? fallbackText = FirstHumanText(fallback);
        return fallbackText ?? UnknownUser;
    }

    public static bool LooksLikeIdentifier(string? value)
    {
        string? normalized = Normalize(value);
        if (normalized is null)
        {
            return false;
        }

        if (Guid.TryParse(normalized, out _))
        {
            return true;
        }

        string compact = normalized.Replace("-", string.Empty, StringComparison.Ordinal);
        return compact.Length >= 24 && compact.All(Uri.IsHexDigit);
    }

    private static string? FirstHumanText(params string?[] values)
    {
        foreach (string? value in values)
        {
            string? normalized = Normalize(value);
            if (normalized is null || LooksLikeIdentifier(normalized))
            {
                continue;
            }

            if (normalized.Contains('@'))
            {
                return ResolveEmailDisplay(normalized);
            }

            return normalized;
        }

        return null;
    }

    private static string? ResolveEmailDisplay(string? email)
    {
        string? normalized = Normalize(email);
        if (normalized is null || !normalized.Contains('@'))
        {
            return null;
        }

        string localPart = normalized.Split('@', 2)[0].Trim();
        return string.IsNullOrWhiteSpace(localPart) || LooksLikeIdentifier(localPart)
            ? normalized
            : localPart;
    }

    private static string JoinNonEmpty(string separator, params string?[] values)
    {
        return string.Join(
            separator,
            values
                .Select(Normalize)
                .Where(value => !string.IsNullOrWhiteSpace(value) && !LooksLikeIdentifier(value)));
    }

    private static string? Normalize(string? value)
    {
        return string.IsNullOrWhiteSpace(value) ? null : value.Trim();
    }
}
