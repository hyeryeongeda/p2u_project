using System;
using System.Collections.Generic;

namespace frontend.Models;

public sealed class AnalysisDocument
{
    public string SchemaVersion { get; init; } = string.Empty;

    public AnalysisMetadata Metadata { get; init; } = new();

    public IReadOnlyList<AnalysisSymbol> Symbols { get; init; } = Array.Empty<AnalysisSymbol>();

    public IReadOnlyList<AnalysisEdge> Edges { get; init; } = Array.Empty<AnalysisEdge>();

    public IReadOnlyList<AnalysisText> Texts { get; init; } = Array.Empty<AnalysisText>();

    public IReadOnlyList<AnalysisConnection> Connections { get; init; } = Array.Empty<AnalysisConnection>();

    public IReadOnlyList<AnalysisWarning> Warnings { get; init; } = Array.Empty<AnalysisWarning>();
}

public sealed class AnalysisMetadata
{
    public string SourceFile { get; init; } = string.Empty;

    public DateTimeOffset? ParseDate { get; init; }

    public string CoordinateSystem { get; init; } = string.Empty;

    public AnalysisDrawingExtents DrawingExtents { get; init; } = new();

    public AnalysisTotals Totals { get; init; } = new();
}

public sealed class AnalysisDrawingExtents
{
    public double X { get; init; }

    public double Y { get; init; }

    public double Width { get; init; }

    public double Height { get; init; }
}

public sealed class AnalysisTotals
{
    public int Symbols { get; init; }

    public int Pipes { get; init; }

    public int Texts { get; init; }

    public int Connections { get; init; }

    public int OrphanPipes { get; init; }
}

public sealed class AnalysisSymbol
{
    public string Id { get; init; } = string.Empty;

    public int? Layer { get; init; }

    public AnalysisBoundingBox Bbox { get; init; } = new();

    public AnalysisPoint Center { get; init; } = new();

    public string ClassImage { get; init; } = string.Empty;

    public string ClassText { get; init; } = string.Empty;

    public string ClassFinal { get; init; } = string.Empty;

    public AnalysisClassEvidence? ClassEvidence { get; init; }

    public string Tag { get; init; } = string.Empty;

    public AnalysisTagParsed? TagParsed { get; init; }

    public string Category { get; init; } = string.Empty;

    public string State { get; init; } = string.Empty;

    public double? Rotation { get; init; }

    public IReadOnlyList<AnalysisPort> Ports { get; init; } = Array.Empty<AnalysisPort>();

    public AnalysisConfidence? Confidence { get; init; }

    public string Source { get; init; } = string.Empty;

    public string ClassHint { get; init; } = string.Empty;
}

public sealed class AnalysisEdge
{
    public string Id { get; init; } = string.Empty;

    public string FromNode { get; init; } = string.Empty;

    public string ToNode { get; init; } = string.Empty;

    public string A { get; init; } = string.Empty;

    public string B { get; init; } = string.Empty;

    public string Direction { get; init; } = string.Empty;

    public string LineKind { get; init; } = string.Empty;

    public string Fluid { get; init; } = string.Empty;

    public IReadOnlyList<IReadOnlyList<double>> Polyline { get; init; } = Array.Empty<IReadOnlyList<double>>();

    public int? ViaComponent { get; init; }

    public int? ViaPipeCount { get; init; }

    public AnalysisConfidence? Confidence { get; init; }
}

public sealed class AnalysisText
{
    public string Id { get; init; } = string.Empty;

    public string Content { get; init; } = string.Empty;

    public double? Confidence { get; init; }

    public AnalysisBoundingBox? Bbox { get; init; }

    public AnalysisPoint? Center { get; init; }

    public string TagType { get; init; } = string.Empty;

    public string Source { get; init; } = string.Empty;

    public string MappedTo { get; init; } = string.Empty;

    public string AttribTag { get; init; } = string.Empty;

    public string Layer { get; init; } = string.Empty;
}

public sealed class AnalysisConnection
{
    public string Id { get; init; } = string.Empty;

    public string FromNode { get; init; } = string.Empty;

    public string ToNode { get; init; } = string.Empty;

    public string Via { get; init; } = string.Empty;

    public int? ViaComponent { get; init; }

    public int? ViaPipeCount { get; init; }

    public AnalysisConfidence? Confidence { get; init; }

    public string Note { get; init; } = string.Empty;

    public bool HasParsingIssue { get; init; }
}

public sealed class AnalysisWarning
{
    public string Code { get; init; } = string.Empty;

    public string Severity { get; init; } = string.Empty;

    public string Message { get; init; } = string.Empty;

    public string Source { get; init; } = string.Empty;

    public string TargetId { get; init; } = string.Empty;
}

public sealed class AnalysisBoundingBox
{
    public double XMin { get; init; }

    public double YMin { get; init; }

    public double XMax { get; init; }

    public double YMax { get; init; }

    public double Width { get; init; }

    public double Height { get; init; }
}

public sealed class AnalysisPoint
{
    public double X { get; init; }

    public double Y { get; init; }
}

public sealed class AnalysisClassEvidence
{
    public string TextMatch { get; init; } = string.Empty;

    public bool? PrefixMatch { get; init; }

    public string Rule { get; init; } = string.Empty;

    public double? DetectConfidence { get; init; }

    public double? ClassConfidence { get; init; }

    public double? MatchConfidence { get; init; }
}

public sealed class AnalysisTagParsed
{
    public string Prefix { get; init; } = string.Empty;

    public string Number { get; init; } = string.Empty;

    public string? Suffix { get; init; }
}

public sealed class AnalysisPort
{
    public string Id { get; init; } = string.Empty;

    public string Side { get; init; } = string.Empty;

    public IReadOnlyList<double> Position { get; init; } = Array.Empty<double>();
}

public sealed class AnalysisConfidence
{
    public double? Detect { get; init; }

    public double? Classification { get; init; }

    public double? Match { get; init; }

    public double? Geometry { get; init; }
}
