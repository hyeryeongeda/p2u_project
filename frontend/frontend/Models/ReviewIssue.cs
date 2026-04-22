namespace frontend.Models;

public class ReviewIssue
{
    public string Id { get; init; } = string.Empty;

    public string Title { get; init; } = string.Empty;

    public string Severity { get; init; } = string.Empty;

    public string Description { get; init; } = string.Empty;

    public double? Confidence { get; init; }

    public string Position { get; init; } = string.Empty;
}
