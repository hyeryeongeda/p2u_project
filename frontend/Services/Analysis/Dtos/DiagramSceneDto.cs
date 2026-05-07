using System.Collections.Generic;
using System.Text.Json.Serialization;

namespace frontend.Services.Analysis.Dtos;

internal sealed class DiagramSceneDto
{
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
}

internal sealed class DiagramViewportDto
{
    [JsonPropertyName("width")]
    public double Width { get; init; }

    [JsonPropertyName("height")]
    public double Height { get; init; }
}

internal sealed class DiagramNodeDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("type")]
    public string? Type { get; init; }

    [JsonPropertyName("x")]
    public double X { get; init; }

    [JsonPropertyName("y")]
    public double Y { get; init; }

    [JsonPropertyName("width")]
    public double Width { get; init; }

    [JsonPropertyName("height")]
    public double Height { get; init; }

    [JsonPropertyName("rotation")]
    public double Rotation { get; init; }

    [JsonPropertyName("zIndex")]
    public int ZIndex { get; init; }

    [JsonPropertyName("z_index")]
    public int? ZIndexSnake { get; init; }

    [JsonPropertyName("symbolAssetKey")]
    public string? SymbolAssetKey { get; init; }

    [JsonPropertyName("symbol_asset_key")]
    public string? SymbolAssetKeySnake { get; init; }

    [JsonPropertyName("templateKey")]
    public string? TemplateKey { get; init; }

    [JsonPropertyName("template_key")]
    public string? TemplateKeySnake { get; init; }

    [JsonPropertyName("label")]
    public string? Label { get; init; }

    [JsonPropertyName("value")]
    public string? Value { get; init; }

    [JsonPropertyName("unit")]
    public string? Unit { get; init; }

    [JsonPropertyName("fillLevel")]
    public double? FillLevel { get; init; }

    [JsonPropertyName("fill_level")]
    public double? FillLevelSnake { get; init; }

    [JsonPropertyName("state")]
    public string? State { get; init; }

    [JsonPropertyName("stateColor")]
    public string? StateColor { get; init; }

    [JsonPropertyName("state_color")]
    public string? StateColorSnake { get; init; }

    [JsonPropertyName("alarmState")]
    public string? AlarmState { get; init; }

    [JsonPropertyName("alarm_state")]
    public string? AlarmStateSnake { get; init; }

    [JsonPropertyName("visibility")]
    public string? Visibility { get; init; }

    [JsonPropertyName("style")]
    public DiagramStyleDto? Style { get; init; }

    [JsonPropertyName("labelStyle")]
    public DiagramTextStyleDto? LabelStyle { get; init; }

    [JsonPropertyName("label_style")]
    public DiagramTextStyleDto? LabelStyleSnake { get; init; }
}

internal sealed class DiagramEdgeDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("from")]
    public string? From { get; init; }

    [JsonPropertyName("to")]
    public string? To { get; init; }

    [JsonPropertyName("pipeSegments")]
    public IReadOnlyList<DiagramPipeSegmentDto>? PipeSegments { get; init; }

    [JsonPropertyName("pipe_segments")]
    public IReadOnlyList<DiagramPipeSegmentDto>? PipeSegmentsSnake { get; init; }

    [JsonPropertyName("polyline")]
    public IReadOnlyList<double[]>? Polyline { get; init; }

    [JsonPropertyName("strokeWidth")]
    public double? StrokeWidth { get; init; }

    [JsonPropertyName("stroke_width")]
    public double? StrokeWidthSnake { get; init; }

    [JsonPropertyName("color")]
    public string? Color { get; init; }

    [JsonPropertyName("zIndex")]
    public int ZIndex { get; init; }

    [JsonPropertyName("z_index")]
    public int? ZIndexSnake { get; init; }

    [JsonPropertyName("routeType")]
    public string? RouteType { get; init; }

    [JsonPropertyName("route_type")]
    public string? RouteTypeSnake { get; init; }

    [JsonPropertyName("visibility")]
    public string? Visibility { get; init; }
}

internal sealed class DiagramPipeSegmentDto
{
    [JsonPropertyName("x1")]
    public double X1 { get; init; }

    [JsonPropertyName("y1")]
    public double Y1 { get; init; }

    [JsonPropertyName("x2")]
    public double X2 { get; init; }

    [JsonPropertyName("y2")]
    public double Y2 { get; init; }
}

internal sealed class DiagramPanelDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("x")]
    public double X { get; init; }

    [JsonPropertyName("y")]
    public double Y { get; init; }

    [JsonPropertyName("width")]
    public double Width { get; init; }

    [JsonPropertyName("height")]
    public double Height { get; init; }

    [JsonPropertyName("zIndex")]
    public int ZIndex { get; init; }

    [JsonPropertyName("z_index")]
    public int? ZIndexSnake { get; init; }

    [JsonPropertyName("title")]
    public string? Title { get; init; }

    [JsonPropertyName("label")]
    public string? Label { get; init; }

    [JsonPropertyName("value")]
    public string? Value { get; init; }

    [JsonPropertyName("unit")]
    public string? Unit { get; init; }

    [JsonPropertyName("panelStyle")]
    public string? PanelStyle { get; init; }

    [JsonPropertyName("panel_style")]
    public string? PanelStyleSnake { get; init; }

    [JsonPropertyName("alarmState")]
    public string? AlarmState { get; init; }

    [JsonPropertyName("alarm_state")]
    public string? AlarmStateSnake { get; init; }

    [JsonPropertyName("state")]
    public string? State { get; init; }

    [JsonPropertyName("stateColor")]
    public string? StateColor { get; init; }

    [JsonPropertyName("state_color")]
    public string? StateColorSnake { get; init; }

    [JsonPropertyName("visibility")]
    public string? Visibility { get; init; }

    [JsonPropertyName("style")]
    public DiagramStyleDto? Style { get; init; }

    [JsonPropertyName("labelStyle")]
    public DiagramTextStyleDto? LabelStyle { get; init; }

    [JsonPropertyName("label_style")]
    public DiagramTextStyleDto? LabelStyleSnake { get; init; }
}

internal sealed class DiagramAnnotationDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("text")]
    public string? Text { get; init; }

    [JsonPropertyName("x")]
    public double X { get; init; }

    [JsonPropertyName("y")]
    public double Y { get; init; }

    [JsonPropertyName("width")]
    public double Width { get; init; }

    [JsonPropertyName("height")]
    public double Height { get; init; }

    [JsonPropertyName("zIndex")]
    public int ZIndex { get; init; }

    [JsonPropertyName("z_index")]
    public int? ZIndexSnake { get; init; }

    [JsonPropertyName("visibility")]
    public string? Visibility { get; init; }

    [JsonPropertyName("style")]
    public DiagramTextStyleDto? Style { get; init; }
}

internal sealed class DiagramStyleDto
{
    [JsonPropertyName("fill")]
    public string? Fill { get; init; }

    [JsonPropertyName("background")]
    public string? Background { get; init; }

    [JsonPropertyName("stroke")]
    public string? Stroke { get; init; }

    [JsonPropertyName("foreground")]
    public string? Foreground { get; init; }

    [JsonPropertyName("borderBrush")]
    public string? BorderBrush { get; init; }

    [JsonPropertyName("border_brush")]
    public string? BorderBrushSnake { get; init; }

    [JsonPropertyName("strokeWidth")]
    public double? StrokeWidth { get; init; }

    [JsonPropertyName("stroke_width")]
    public double? StrokeWidthSnake { get; init; }

    [JsonPropertyName("borderThickness")]
    public double? BorderThickness { get; init; }

    [JsonPropertyName("border_thickness")]
    public double? BorderThicknessSnake { get; init; }

    [JsonPropertyName("fontFamily")]
    public string? FontFamily { get; init; }

    [JsonPropertyName("font_family")]
    public string? FontFamilySnake { get; init; }

    [JsonPropertyName("fontWeight")]
    public string? FontWeight { get; init; }

    [JsonPropertyName("font_weight")]
    public string? FontWeightSnake { get; init; }

    [JsonPropertyName("fontSize")]
    public double? FontSize { get; init; }

    [JsonPropertyName("font_size")]
    public double? FontSizeSnake { get; init; }

    [JsonPropertyName("padding")]
    public double? Padding { get; init; }
}

internal sealed class DiagramTextStyleDto
{
    [JsonPropertyName("color")]
    public string? Color { get; init; }

    [JsonPropertyName("fontFamily")]
    public string? FontFamily { get; init; }

    [JsonPropertyName("font_family")]
    public string? FontFamilySnake { get; init; }

    [JsonPropertyName("fontWeight")]
    public string? FontWeight { get; init; }

    [JsonPropertyName("font_weight")]
    public string? FontWeightSnake { get; init; }

    [JsonPropertyName("fontSize")]
    public double? FontSize { get; init; }

    [JsonPropertyName("font_size")]
    public double? FontSizeSnake { get; init; }

    [JsonPropertyName("alignment")]
    public string? Alignment { get; init; }
}
