using System;
using System.Collections.Generic;
using frontend.Models.Diagram;

namespace frontend.Models;

public class AnalysisResult
{
    public string DrawingId { get; init; } = string.Empty;

    public AnalysisDocument? Document { get; init; }

    public string Summary { get; init; } = string.Empty;

    public IReadOnlyList<string> ExtractedObjects { get; init; } = Array.Empty<string>();

    public IReadOnlyList<string> Connections { get; init; } = Array.Empty<string>();

    public IReadOnlyList<AnalysisElement> Symbols { get; init; } = Array.Empty<AnalysisElement>();

    public IReadOnlyList<AnalysisElement> Pipes { get; init; } = Array.Empty<AnalysisElement>();

    public IReadOnlyList<AnalysisElement> Equipment { get; init; } = Array.Empty<AnalysisElement>();

    public IReadOnlyList<ReviewIssue> ReviewIssues { get; init; } = Array.Empty<ReviewIssue>();

    public double? Confidence { get; init; }

    public DiagramScene? DiagramScene { get; init; }

    public string GeneratedDrawingSummary { get; init; } = string.Empty;

    public IReadOnlyList<string> ReflectedElements { get; init; } = Array.Empty<string>();

    public string VisualizationHint { get; init; } = string.Empty;
}
