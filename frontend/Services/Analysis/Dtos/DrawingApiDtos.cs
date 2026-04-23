using System.Collections.Generic;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace frontend.Services.Analysis.Dtos;

internal sealed class DrawingUploadResponseDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("drawingId")]
    public string? DrawingId { get; init; }

    [JsonPropertyName("drawing_id")]
    public string? DrawingIdSnake { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonPropertyName("drawing")]
    public JsonElement? Drawing { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingRunResponseDto
{
    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingStatusResponseDto
{
    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("state")]
    public string? State { get; init; }

    [JsonPropertyName("analysisStatus")]
    public string? AnalysisStatus { get; init; }

    [JsonPropertyName("analysis_status")]
    public string? AnalysisStatusSnake { get; init; }

    [JsonPropertyName("progress")]
    public int? Progress { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("detail")]
    public string? Detail { get; init; }

    [JsonPropertyName("error")]
    public string? Error { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonPropertyName("result")]
    public JsonElement? Result { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingResultResponseDto
{
    [JsonPropertyName("summary")]
    public string? Summary { get; init; }

    [JsonPropertyName("confidence")]
    public double? Confidence { get; init; }

    [JsonPropertyName("scene")]
    public DiagramViewportDto? Scene { get; init; }

    [JsonPropertyName("nodes")]
    public IReadOnlyList<DiagramNodeDto>? Nodes { get; init; }

    [JsonPropertyName("edges")]
    public IReadOnlyList<DiagramEdgeDto>? Edges { get; init; }

    [JsonPropertyName("panels")]
    public IReadOnlyList<DiagramPanelDto>? Panels { get; init; }

    [JsonPropertyName("annotations")]
    public IReadOnlyList<DiagramAnnotationDto>? Annotations { get; init; }

    [JsonPropertyName("backgroundStyle")]
    public DiagramStyleDto? BackgroundStyle { get; init; }

    [JsonPropertyName("background_style")]
    public DiagramStyleDto? BackgroundStyleSnake { get; init; }

    [JsonPropertyName("symbols")]
    public IReadOnlyList<DrawingElementDto>? Symbols { get; init; }

    [JsonPropertyName("detectedSymbols")]
    public IReadOnlyList<DrawingElementDto>? DetectedSymbols { get; init; }

    [JsonPropertyName("detected_symbols")]
    public IReadOnlyList<DrawingElementDto>? DetectedSymbolsSnake { get; init; }

    [JsonPropertyName("pipes")]
    public IReadOnlyList<DrawingElementDto>? Pipes { get; init; }

    [JsonPropertyName("equipment")]
    public IReadOnlyList<DrawingElementDto>? Equipment { get; init; }

    [JsonPropertyName("issues")]
    public IReadOnlyList<DrawingIssueDto>? Issues { get; init; }

    [JsonPropertyName("reviewIssues")]
    public IReadOnlyList<DrawingIssueDto>? ReviewIssues { get; init; }

    [JsonPropertyName("review_issues")]
    public IReadOnlyList<DrawingIssueDto>? ReviewIssuesSnake { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonPropertyName("result")]
    public JsonElement? Result { get; init; }

    [JsonPropertyName("drawing")]
    public JsonElement? Drawing { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingElementDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("label")]
    public string? Label { get; init; }

    [JsonPropertyName("tag")]
    public string? Tag { get; init; }

    [JsonPropertyName("type")]
    public string? Type { get; init; }

    [JsonPropertyName("kind")]
    public string? Kind { get; init; }

    [JsonPropertyName("confidence")]
    public double? Confidence { get; init; }

    [JsonPropertyName("score")]
    public double? Score { get; init; }

    [JsonPropertyName("position")]
    public JsonElement? Position { get; init; }

    [JsonPropertyName("bbox")]
    public JsonElement? BoundingBox { get; init; }

    [JsonPropertyName("boundingBox")]
    public JsonElement? BoundingBoxCamel { get; init; }

    [JsonPropertyName("bounding_box")]
    public JsonElement? BoundingBoxSnake { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingIssueDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("title")]
    public string? Title { get; init; }

    [JsonPropertyName("severity")]
    public string? Severity { get; init; }

    [JsonPropertyName("description")]
    public string? Description { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("confidence")]
    public double? Confidence { get; init; }

    [JsonPropertyName("position")]
    public JsonElement? Position { get; init; }

    [JsonPropertyName("bbox")]
    public JsonElement? BoundingBox { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

public sealed class DrawingSummaryDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("drawingId")]
    public string? DrawingId { get; init; }

    [JsonPropertyName("drawing_id")]
    public string? DrawingIdSnake { get; init; }

    [JsonPropertyName("fileName")]
    public string? FileName { get; init; }

    [JsonPropertyName("file_name")]
    public string? FileNameSnake { get; init; }

    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("createdAt")]
    public string? CreatedAt { get; init; }

    [JsonPropertyName("created_at")]
    public string? CreatedAtSnake { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingsListResponseDto
{
    [JsonPropertyName("drawings")]
    public IReadOnlyList<DrawingSummaryDto>? Drawings { get; init; }

    [JsonPropertyName("items")]
    public IReadOnlyList<DrawingSummaryDto>? Items { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}
