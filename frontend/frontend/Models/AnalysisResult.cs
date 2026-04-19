using System;
using System.Collections.Generic;

namespace frontend.Models;

public class AnalysisResult
{
    public string Summary { get; init; } = string.Empty;

    public IReadOnlyList<string> ExtractedObjects { get; init; } = Array.Empty<string>();

    public IReadOnlyList<string> Connections { get; init; } = Array.Empty<string>();

    public IReadOnlyList<ReviewIssue> ReviewIssues { get; init; } = Array.Empty<ReviewIssue>();

    public string GeneratedDrawingSummary { get; init; } = string.Empty;

    public IReadOnlyList<string> ReflectedElements { get; init; } = Array.Empty<string>();

    public string VisualizationHint { get; init; } = string.Empty;
}
