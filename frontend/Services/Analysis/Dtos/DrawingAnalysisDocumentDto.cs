using System.Collections.Generic;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace frontend.Services.Analysis.Dtos;

internal class DrawingAnalysisDocumentDto
{
    [JsonPropertyName("schemaVersion")]
    public string? SchemaVersion { get; init; }

    [JsonPropertyName("metadata")]
    public DrawingAnalysisMetadataDto? Metadata { get; init; }

    [JsonPropertyName("symbols")]
    public IReadOnlyList<DrawingAnalysisSymbolDto>? Symbols { get; init; }

    [JsonPropertyName("edges")]
    public IReadOnlyList<DrawingAnalysisEdgeDto>? Edges { get; init; }

    [JsonPropertyName("texts")]
    public IReadOnlyList<DrawingAnalysisTextDto>? Texts { get; init; }

    [JsonPropertyName("connections")]
    public IReadOnlyList<DrawingAnalysisConnectionDto>? Connections { get; init; }

    [JsonPropertyName("warnings")]
    public IReadOnlyList<DrawingAnalysisWarningDto>? Warnings { get; init; }
}

internal sealed class DrawingAnalysisMetadataDto
{
    [JsonPropertyName("sourceFile")]
    public string? SourceFile { get; init; }

    [JsonPropertyName("parseDate")]
    public string? ParseDate { get; init; }

    [JsonPropertyName("coordinateSystem")]
    public string? CoordinateSystem { get; init; }

    [JsonPropertyName("drawingExtents")]
    public DrawingAnalysisExtentsDto? DrawingExtents { get; init; }

    [JsonPropertyName("totals")]
    public DrawingAnalysisTotalsDto? Totals { get; init; }
}

internal sealed class DrawingAnalysisExtentsDto
{
    [JsonPropertyName("x")]
    public double X { get; init; }

    [JsonPropertyName("y")]
    public double Y { get; init; }

    [JsonPropertyName("width")]
    public double Width { get; init; }

    [JsonPropertyName("height")]
    public double Height { get; init; }
}

internal sealed class DrawingAnalysisTotalsDto
{
    [JsonPropertyName("symbols")]
    public int Symbols { get; init; }

    [JsonPropertyName("pipes")]
    public int Pipes { get; init; }

    [JsonPropertyName("texts")]
    public int Texts { get; init; }

    [JsonPropertyName("connections")]
    public int Connections { get; init; }

    [JsonPropertyName("orphanPipes")]
    public int OrphanPipes { get; init; }
}

internal sealed class DrawingAnalysisSymbolDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("layer")]
    public int? Layer { get; init; }

    [JsonPropertyName("bbox")]
    public DrawingAnalysisBoundingBoxDto? Bbox { get; init; }

    [JsonPropertyName("center")]
    public DrawingAnalysisPointDto? Center { get; init; }

    [JsonPropertyName("class_image")]
    public string? ClassImage { get; init; }

    [JsonPropertyName("class_text")]
    public string? ClassText { get; init; }

    [JsonPropertyName("class_final")]
    public string? ClassFinal { get; init; }

    [JsonPropertyName("class_evidence")]
    public DrawingAnalysisClassEvidenceDto? ClassEvidence { get; init; }

    [JsonPropertyName("tag")]
    public string? Tag { get; init; }

    [JsonPropertyName("tag_parsed")]
    public DrawingAnalysisTagParsedDto? TagParsed { get; init; }

    [JsonPropertyName("category")]
    public string? Category { get; init; }

    [JsonPropertyName("state")]
    public string? State { get; init; }

    [JsonPropertyName("rotation")]
    public double? Rotation { get; init; }

    [JsonPropertyName("ports")]
    public IReadOnlyList<DrawingAnalysisPortDto>? Ports { get; init; }

    [JsonPropertyName("conf")]
    public DrawingAnalysisConfidenceDto? Confidence { get; init; }

    [JsonPropertyName("source")]
    public string? Source { get; init; }

    [JsonPropertyName("class_hint")]
    public string? ClassHint { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingAnalysisEdgeDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("from_node")]
    public string? FromNode { get; init; }

    [JsonPropertyName("to_node")]
    public string? ToNode { get; init; }

    [JsonPropertyName("a")]
    public string? A { get; init; }

    [JsonPropertyName("b")]
    public string? B { get; init; }

    [JsonPropertyName("direction")]
    public string? Direction { get; init; }

    [JsonPropertyName("line_kind")]
    public string? LineKind { get; init; }

    [JsonPropertyName("fluid")]
    public string? Fluid { get; init; }

    [JsonPropertyName("polyline")]
    public IReadOnlyList<double[]>? Polyline { get; init; }

    [JsonPropertyName("via_component")]
    public int? ViaComponent { get; init; }

    [JsonPropertyName("via_pipe_count")]
    public int? ViaPipeCount { get; init; }

    [JsonPropertyName("conf")]
    public DrawingAnalysisConfidenceDto? Confidence { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingAnalysisTextDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("content")]
    public string? Content { get; init; }

    [JsonPropertyName("text")]
    public string? Text { get; init; }

    [JsonPropertyName("confidence")]
    public double? Confidence { get; init; }

    [JsonPropertyName("bbox")]
    public DrawingAnalysisBoundingBoxDto? Bbox { get; init; }

    [JsonPropertyName("center")]
    public DrawingAnalysisPointDto? Center { get; init; }

    [JsonPropertyName("tag_type")]
    public string? TagType { get; init; }

    [JsonPropertyName("source")]
    public string? Source { get; init; }

    [JsonPropertyName("mapped_to")]
    public string? MappedTo { get; init; }

    [JsonPropertyName("attrib_tag")]
    public string? AttribTag { get; init; }

    [JsonPropertyName("layer")]
    public string? Layer { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingAnalysisConnectionDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("from_node")]
    public string? FromNode { get; init; }

    [JsonPropertyName("to_node")]
    public string? ToNode { get; init; }

    [JsonPropertyName("via")]
    public string? Via { get; init; }

    [JsonPropertyName("via_component")]
    public int? ViaComponent { get; init; }

    [JsonPropertyName("via_pipe_count")]
    public int? ViaPipeCount { get; init; }

    [JsonPropertyName("conf")]
    public DrawingAnalysisConfidenceDto? Confidence { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingAnalysisWarningDto
{
    [JsonPropertyName("code")]
    public string? Code { get; init; }

    [JsonPropertyName("severity")]
    public string? Severity { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("source")]
    public string? Source { get; init; }

    [JsonPropertyName("targetId")]
    public string? TargetId { get; init; }

    [JsonPropertyName("target_id")]
    public string? TargetIdSnake { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingAnalysisBoundingBoxDto
{
    [JsonPropertyName("xmin")]
    public double XMin { get; init; }

    [JsonPropertyName("ymin")]
    public double YMin { get; init; }

    [JsonPropertyName("xmax")]
    public double XMax { get; init; }

    [JsonPropertyName("ymax")]
    public double YMax { get; init; }

    [JsonPropertyName("width")]
    public double Width { get; init; }

    [JsonPropertyName("height")]
    public double Height { get; init; }
}

internal sealed class DrawingAnalysisPointDto
{
    [JsonPropertyName("x")]
    public double X { get; init; }

    [JsonPropertyName("y")]
    public double Y { get; init; }
}

internal sealed class DrawingAnalysisClassEvidenceDto
{
    [JsonPropertyName("text_match")]
    public string? TextMatch { get; init; }

    [JsonPropertyName("prefix_match")]
    public bool? PrefixMatch { get; init; }

    [JsonPropertyName("rule")]
    public string? Rule { get; init; }

    [JsonPropertyName("detect_conf")]
    public double? DetectConfidence { get; init; }

    [JsonPropertyName("class_conf")]
    public double? ClassConfidence { get; init; }

    [JsonPropertyName("match_conf")]
    public double? MatchConfidence { get; init; }
}

internal sealed class DrawingAnalysisTagParsedDto
{
    [JsonPropertyName("prefix")]
    public string? Prefix { get; init; }

    [JsonPropertyName("num")]
    public string? Number { get; init; }

    [JsonPropertyName("suffix")]
    public string? Suffix { get; init; }
}

internal sealed class DrawingAnalysisPortDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("side")]
    public string? Side { get; init; }

    [JsonPropertyName("pos")]
    public double[]? Position { get; init; }
}

internal sealed class DrawingAnalysisConfidenceDto
{
    [JsonPropertyName("detect")]
    public double? Detect { get; init; }

    [JsonPropertyName("class")]
    public double? Classification { get; init; }

    [JsonPropertyName("match")]
    public double? Match { get; init; }

    [JsonPropertyName("geometry")]
    public double? Geometry { get; init; }
}
