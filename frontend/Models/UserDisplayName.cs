using System;
using System.Linq;

namespace frontend.Models;

public static class UserDisplayName
{
    public const string UnknownUser = "\uC54C \uC218 \uC5C6\uB294 \uC0AC\uC6A9\uC790";

    private enum CandidateKind
    {
        HumanText,
        Email,
        Preformatted
    }

    private readonly record struct DisplayNameCandidate(string? Value, CandidateKind Kind);

    public static string Resolve(
        string? displayName = null,
        string? name = null,
        string? username = null,
        string? email = null,
        string? departmentName = null,
        string? role = null,
        string? fallback = null)
    {
        DisplayNameCandidate[] candidates =
        [
            new(displayName, CandidateKind.HumanText),
            new(name, CandidateKind.HumanText),
            new(username, CandidateKind.HumanText),
            new(email, CandidateKind.Email),
            new(BuildDepartmentRoleDisplay(departmentName, role), CandidateKind.Preformatted),
            new(fallback, CandidateKind.HumanText)
        ];

        foreach (DisplayNameCandidate candidate in candidates)
        {
            string? resolved = ResolveCandidate(candidate);
            if (resolved is not null)
            {
                return resolved;
            }
        }

        return UnknownUser;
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

    private static string? ResolveCandidate(DisplayNameCandidate candidate)
    {
        return candidate.Kind switch
        {
            CandidateKind.HumanText => ResolveHumanText(candidate.Value),
            CandidateKind.Email => ResolveEmailDisplay(candidate.Value),
            CandidateKind.Preformatted => Normalize(candidate.Value),
            _ => null
        };
    }

    private static string? ResolveHumanText(string? value)
    {
        string? normalized = Normalize(value);
        if (normalized is null || LooksLikeIdentifier(normalized))
        {
            return null;
        }

        return normalized.Contains('@')
            ? ResolveEmailDisplay(normalized)
            : normalized;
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

    private static string? BuildDepartmentRoleDisplay(string? departmentName, string? role)
    {
        string value = string.Join(
            " / ",
            new[] { departmentName, role }
                .Select(Normalize)
                .Where(IsHumanReadableDisplayName));

        return string.IsNullOrWhiteSpace(value) ? null : value;
    }

    private static bool IsHumanReadableDisplayName(string? value)
    {
        return !string.IsNullOrWhiteSpace(value) && !LooksLikeIdentifier(value);
    }

    private static string? Normalize(string? value)
    {
        return string.IsNullOrWhiteSpace(value) ? null : value.Trim();
    }
}
