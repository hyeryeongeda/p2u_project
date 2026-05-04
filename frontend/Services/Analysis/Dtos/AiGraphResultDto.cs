using System.Collections.Generic;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace frontend.Services.Analysis.Dtos;

internal sealed class AiGraphResultDto
{
    [JsonPropertyName("image_size_px")]
    public IReadOnlyList<double>? ImageSizePx { get; init; }

    [JsonPropertyName("image_path")]
    public string? ImagePath { get; init; }

    [JsonPropertyName("nodes")]
    public IReadOnlyList<AiGraphNodeDto>? Nodes { get; init; }

    [JsonPropertyName("edges")]
    public IReadOnlyList<AiGraphEdgeDto>? Edges { get; init; }

    [JsonPropertyName("groups")]
    public IReadOnlyList<AiGraphGroupDto>? Groups { get; init; }
}

internal sealed class AiGraphNodeDto
{
    [JsonPropertyName("node_id")]
    public string? NodeId { get; init; }

    [JsonPropertyName("type")]
    public string? Type { get; init; }

    [JsonPropertyName("bbox_px")]
    public IReadOnlyList<double>? BboxPx { get; init; }

    [JsonPropertyName("category")]
    public string? Category { get; init; }

    [JsonPropertyName("category_conf")]
    public double? CategoryConfidence { get; init; }

    [JsonPropertyName("essential")]
    public bool? Essential { get; init; }

    [JsonPropertyName("essential_conf")]
    public double? EssentialConfidence { get; init; }

    [JsonPropertyName("tag")]
    public string? Tag { get; init; }

    [JsonPropertyName("pipe_groups")]
    public IReadOnlyList<JsonElement>? PipeGroups { get; init; }

    [JsonPropertyName("reachable_symbols")]
    public IReadOnlyList<JsonElement>? ReachableSymbols { get; init; }

    // AI 그래프 스키마에 노드 필드가 추가되어도 역직렬화가 깨지지 않도록 보관한다.
    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class AiGraphEdgeDto
{
    [JsonPropertyName("edge_id")]
    public string? EdgeId { get; init; }

    [JsonPropertyName("type")]
    public string? Type { get; init; }

    [JsonPropertyName("polyline_px")]
    public IReadOnlyList<double[]>? PolylinePx { get; init; }

    [JsonPropertyName("length_px")]
    public double? LengthPx { get; init; }

    [JsonPropertyName("from_node")]
    public string? FromNode { get; init; }

    [JsonPropertyName("to_node")]
    public string? ToNode { get; init; }

    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("pipe_group_id")]
    public JsonElement? PipeGroupId { get; init; }

    [JsonPropertyName("group_status")]
    public string? GroupStatus { get; init; }

    [JsonPropertyName("layers")]
    public IReadOnlyList<string>? Layers { get; init; }

    [JsonPropertyName("line_numbers")]
    public IReadOnlyList<string>? LineNumbers { get; init; }

    [JsonPropertyName("line_sizes")]
    public IReadOnlyList<string>? LineSizes { get; init; }

    [JsonPropertyName("logical_group_id")]
    public JsonElement? LogicalGroupId { get; init; }

    // AI 그래프 스키마에 엣지 필드가 추가되어도 역직렬화가 깨지지 않도록 보관한다.
    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class AiGraphGroupDto
{
    [JsonPropertyName("group_id")]
    public JsonElement? GroupId { get; init; }

    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("n_pipes")]
    public int? PipeCount { get; init; }

    [JsonPropertyName("n_symbols")]
    public int? SymbolCount { get; init; }

    [JsonPropertyName("pipe_ids")]
    public IReadOnlyList<string>? PipeIds { get; init; }

    [JsonPropertyName("symbol_ids")]
    public IReadOnlyList<string>? SymbolIds { get; init; }

    // AI 그래프 스키마에 그룹 필드가 추가되어도 역직렬화가 깨지지 않도록 보관한다.
    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}
