using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using frontend.Models.Diagram;
using frontend.Services.Analysis.Dtos;

namespace frontend.Services.Analysis;

internal static class AiGraphSceneMapper
{
    private const double DefaultSceneWidth = 1920d;
    private const double DefaultSceneHeight = 1080d;
    private const double MinimumNodeSize = 24d;
    private const double DefaultNodeSize = 72d;
    private const double MaximumNodeSize = 420d;
    private const string CommonSensorAssetKey = "Sensors/CommonSensor.png";
    private const string FlowMeterAssetKey = "Sensors/FlowMeter.png";
    private const string PressureAssetKey = "Sensors/Pressure.png";
    private const string TemperatureAssetKey = "Sensors/Temperature.png";
    private const string ExternalUnitAssetKey = "Units/ExternalUnit.png";
    private const string DrainBoxAssetKey = "Panels/DrainBox.png";

    public static DiagramScene Map(AiGraphResultDto dto)
    {
        ArgumentNullException.ThrowIfNull(dto);

        DiagramNode[] nodes = MapNodes(dto.Nodes).ToArray();
        DiagramAnnotation[] annotations = MapTextAnnotations(dto.Nodes).ToArray();
        DiagramScene scene = new()
        {
            Width = ResolveSceneDimension(dto.ImageSizePx, 0, DefaultSceneWidth),
            Height = ResolveSceneDimension(dto.ImageSizePx, 1, DefaultSceneHeight),
            BackgroundStyle = new DiagramStyle
            {
                Background = "#10263B"
            },
            Nodes = nodes,
            Edges = MapEdges(dto.Edges, nodes),
            Panels = Array.Empty<DiagramPanel>(),
            Annotations = annotations
        };

        return DiagramSceneNormalizer.Normalize(scene, FirstNotEmpty(dto.ImagePath, "ai-graph") ?? "ai-graph");
    }

    private static IReadOnlyList<DiagramNode> MapNodes(IReadOnlyList<AiGraphNodeDto>? nodes)
    {
        if (nodes is null || nodes.Count == 0)
        {
            return Array.Empty<DiagramNode>();
        }

        List<DiagramNode> mappedNodes = [];
        int fallbackIndex = 0;

        foreach (AiGraphNodeDto node in nodes)
        {
            if (IsTextOnlyNode(node))
            {
                continue;
            }

            if (!TryResolveNodeBounds(node, out AiGraphNodeBounds bounds))
            {
                continue;
            }

            string id = FirstNotEmpty(node.NodeId, node.Tag, $"node-{fallbackIndex}") ?? $"node-{fallbackIndex}";
            AiGraphNodeMapping mapping = ResolveNodeMapping(node);
            bool isOtherSymbol = DiagramSymbolVisibilityPolicy.IsOtherSymbol(GetNodeMappingCandidates(node));
            string label = FirstNotEmpty(
                    TryGetExtraString(node, "class_final", "class_text", "class", "class_hint", "class_image"),
                    node.Tag,
                    TryGetExtraString(node, "name", "label"),
                    node.NodeId,
                    id)
                ?? id;

            mappedNodes.Add(new DiagramNode
            {
                Id = id,
                Type = mapping.NodeType,
                TemplateKey = mapping.TemplateKey,
                SymbolAssetKey = mapping.SymbolAssetKey,
                X = bounds.X,
                Y = bounds.Y,
                Width = bounds.Width,
                Height = bounds.Height,
                Rotation = 0d,
                ZIndex = 20,
                Label = label,
                Value = string.Empty,
                Unit = string.Empty,
                State = node.Essential == true ? "essential" : "normal",
                StateColor = ResolveNodeStateColor(mapping.TemplateKey, node.Essential),
                AlarmState = string.Empty,
                FillLevel = mapping.TemplateKey == "tank" ? 0.45d : 0d,
                IsVisible = !isOtherSymbol,
                Style = BuildNodeStyle(mapping.TemplateKey),
                LabelStyle = new DiagramTextStyle
                {
                    Color = "#E8F6FF",
                    FontWeight = "SemiBold",
                    FontSize = 12d
                }
            });

            fallbackIndex++;
        }

        return mappedNodes;
    }

    private static IReadOnlyList<DiagramAnnotation> MapTextAnnotations(IReadOnlyList<AiGraphNodeDto>? nodes)
    {
        if (nodes is null || nodes.Count == 0)
        {
            return Array.Empty<DiagramAnnotation>();
        }

        List<DiagramAnnotation> annotations = [];
        int fallbackIndex = 0;

        foreach (AiGraphNodeDto node in nodes)
        {
            if (!IsTextOnlyNode(node)
                || !TryResolveAnnotationBounds(node, out AiGraphNodeBounds bounds))
            {
                continue;
            }

            string text = FirstNotEmpty(
                    node.Tag,
                    TryGetExtraString(node, "matched_tag_text", "text", "content", "label", "name", "class_text"),
                    node.NodeId,
                    $"text-{fallbackIndex}")
                ?? $"text-{fallbackIndex}";

            annotations.Add(new DiagramAnnotation
            {
                Id = FirstNotEmpty(node.NodeId, $"text-{fallbackIndex}") ?? $"text-{fallbackIndex}",
                Text = text,
                X = bounds.X,
                Y = bounds.Y,
                Width = bounds.Width,
                Height = bounds.Height,
                ZIndex = 40,
                IsVisible = true,
                Style = new DiagramTextStyle
                {
                    Color = "#D6EAF7",
                    FontWeight = "SemiBold",
                    FontSize = 13d
                }
            });

            fallbackIndex++;
        }

        return annotations;
    }

    private static IReadOnlyList<DiagramEdge> MapEdges(
        IReadOnlyList<AiGraphEdgeDto>? edges,
        IReadOnlyCollection<DiagramNode> nodes)
    {
        if (edges is null || edges.Count == 0)
        {
            return Array.Empty<DiagramEdge>();
        }

        List<DiagramEdge> mappedEdges = [];
        Dictionary<string, DiagramNode> nodesById = nodes
            .Where(node => !string.IsNullOrWhiteSpace(node.Id))
            .GroupBy(node => node.Id, StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.First(), StringComparer.Ordinal);
        int fallbackIndex = 0;

        foreach (AiGraphEdgeDto edge in edges)
        {
            string id = FirstNotEmpty(
                    edge.EdgeId,
                    ToDisplayValue(edge.LogicalGroupId),
                    ToDisplayValue(edge.PipeGroupId),
                    $"edge-{fallbackIndex}")
                ?? $"edge-{fallbackIndex}";
            IReadOnlyList<DiagramSegment> segments = BuildSegments(edge.PolylinePx);
            if (segments.Count == 0)
            {
                segments = BuildEndpointFallbackSegments(edge, nodesById);
            }

            if (segments.Count == 0)
            {
                fallbackIndex++;
                continue;
            }

            mappedEdges.Add(new DiagramEdge
            {
                Id = id,
                From = edge.FromNode ?? string.Empty,
                To = edge.ToNode ?? string.Empty,
                Segments = segments,
                StrokeWidth = 3d,
                Color = ResolveEdgeColor(edge),
                ZIndex = 5,
                RouteType = FirstNotEmpty(edge.Type, edge.Status, edge.GroupStatus) ?? string.Empty,
                IsVisible = true
            });

            fallbackIndex++;
        }

        return mappedEdges;
    }

    private static IReadOnlyList<DiagramSegment> BuildSegments(IReadOnlyList<double[]>? polyline)
    {
        if (polyline is null || polyline.Count < 2)
        {
            return Array.Empty<DiagramSegment>();
        }

        List<DiagramSegment> segments = [];

        for (int index = 1; index < polyline.Count; index++)
        {
            double[] start = polyline[index - 1];
            double[] end = polyline[index];

            if (start.Length < 2 || end.Length < 2)
            {
                continue;
            }

            DiagramSegment segment = new()
            {
                X1 = start[0],
                Y1 = start[1],
                X2 = end[0],
                Y2 = end[1]
            };

            if (IsValidSegment(segment))
            {
                segments.Add(segment);
            }
        }

        return segments;
    }

    private static IReadOnlyList<DiagramSegment> BuildEndpointFallbackSegments(
        AiGraphEdgeDto edge,
        IReadOnlyDictionary<string, DiagramNode> nodesById)
    {
        if (string.IsNullOrWhiteSpace(edge.FromNode)
            || string.IsNullOrWhiteSpace(edge.ToNode)
            || !nodesById.TryGetValue(edge.FromNode, out DiagramNode? fromNode)
            || !nodesById.TryGetValue(edge.ToNode, out DiagramNode? toNode))
        {
            return Array.Empty<DiagramSegment>();
        }

        DiagramSegment segment = new()
        {
            X1 = fromNode.X + (fromNode.Width / 2d),
            Y1 = fromNode.Y + (fromNode.Height / 2d),
            X2 = toNode.X + (toNode.Width / 2d),
            Y2 = toNode.Y + (toNode.Height / 2d)
        };

        return IsValidSegment(segment)
            ? new[] { segment }
            : Array.Empty<DiagramSegment>();
    }

    private static double ResolveSceneDimension(IReadOnlyList<double>? imageSizePx, int index, double fallback)
    {
        if (imageSizePx is { Count: > 1 } && imageSizePx[index] > 0d)
        {
            return imageSizePx[index];
        }

        return fallback;
    }

    private static double ResolveNodeSize(double value)
    {
        if (IsFinite(value) && value > 0d)
        {
            return Math.Clamp(value, MinimumNodeSize, MaximumNodeSize);
        }

        return DefaultNodeSize;
    }

    private static bool TryResolveNodeBounds(AiGraphNodeDto node, out AiGraphNodeBounds bounds)
    {
        if (TryReadBoundingBox(node, out AiGraphRawBounds rawBounds))
        {
            bounds = NormalizeBounds(rawBounds);
            return true;
        }

        if (TryReadPoint(node, out (double X, double Y) center))
        {
            (double width, double height) = ReadSize(node);
            bounds = new AiGraphNodeBounds(
                center.X - (width / 2d),
                center.Y - (height / 2d),
                width,
                height);
            return IsFinite(bounds.X) && IsFinite(bounds.Y);
        }

        bounds = default;
        return false;
    }

    private static bool TryResolveAnnotationBounds(AiGraphNodeDto node, out AiGraphNodeBounds bounds)
    {
        if (TryReadBoundingBox(node, out AiGraphRawBounds rawBounds))
        {
            double left = Math.Min(rawBounds.X1, rawBounds.X2);
            double top = Math.Min(rawBounds.Y1, rawBounds.Y2);
            double right = Math.Max(rawBounds.X1, rawBounds.X2);
            double bottom = Math.Max(rawBounds.Y1, rawBounds.Y2);
            bounds = new AiGraphNodeBounds(
                left,
                top,
                Math.Max(1d, right - left),
                Math.Max(1d, bottom - top));
            return IsFinite(bounds.X) && IsFinite(bounds.Y);
        }

        return TryResolveNodeBounds(node, out bounds);
    }

    private static AiGraphNodeBounds NormalizeBounds(AiGraphRawBounds rawBounds)
    {
        double left = Math.Min(rawBounds.X1, rawBounds.X2);
        double top = Math.Min(rawBounds.Y1, rawBounds.Y2);
        double right = Math.Max(rawBounds.X1, rawBounds.X2);
        double bottom = Math.Max(rawBounds.Y1, rawBounds.Y2);
        double centerX = (left + right) / 2d;
        double centerY = (top + bottom) / 2d;
        double width = ResolveNodeSize(right - left);
        double height = ResolveNodeSize(bottom - top);

        return new AiGraphNodeBounds(
            centerX - (width / 2d),
            centerY - (height / 2d),
            width,
            height);
    }

    private static bool TryReadBoundingBox(AiGraphNodeDto node, out AiGraphRawBounds bounds)
    {
        if (TryReadBoundingBox(node.BboxPx, out bounds))
        {
            return true;
        }

        if (node.Extra is null)
        {
            return false;
        }

        foreach (string key in new[] { "bbox_px", "bbox", "boundingBox", "bounding_box" })
        {
            if (TryGetExtraProperty(node.Extra, key, out JsonElement value)
                && TryReadBoundingBox(value, out bounds))
            {
                return true;
            }
        }

        return false;
    }

    private static bool TryReadBoundingBox(IReadOnlyList<double>? values, out AiGraphRawBounds bounds)
    {
        if (values is { Count: >= 4 }
            && IsFinite(values[0])
            && IsFinite(values[1])
            && IsFinite(values[2])
            && IsFinite(values[3]))
        {
            bounds = new AiGraphRawBounds(values[0], values[1], values[2], values[3]);
            return true;
        }

        bounds = default;
        return false;
    }

    private static bool TryReadBoundingBox(JsonElement value, out AiGraphRawBounds bounds)
    {
        if (value.ValueKind == JsonValueKind.Array)
        {
            double[] values = value.EnumerateArray()
                .Select(ReadNullableDouble)
                .Where(number => number is not null)
                .Select(number => number!.Value)
                .Take(4)
                .ToArray();

            if (values.Length >= 4)
            {
                bounds = new AiGraphRawBounds(values[0], values[1], values[2], values[3]);
                return true;
            }
        }

        if (value.ValueKind == JsonValueKind.Object)
        {
            if (TryReadObjectDouble(value, out double xMin, "xmin", "x_min", "left", "x1")
                && TryReadObjectDouble(value, out double yMin, "ymin", "y_min", "top", "y1")
                && TryReadObjectDouble(value, out double xMax, "xmax", "x_max", "right", "x2")
                && TryReadObjectDouble(value, out double yMax, "ymax", "y_max", "bottom", "y2"))
            {
                bounds = new AiGraphRawBounds(xMin, yMin, xMax, yMax);
                return true;
            }

            if (TryReadObjectDouble(value, out double x, "x", "left")
                && TryReadObjectDouble(value, out double y, "y", "top")
                && TryReadObjectDouble(value, out double width, "width", "w")
                && TryReadObjectDouble(value, out double height, "height", "h"))
            {
                bounds = new AiGraphRawBounds(x, y, x + width, y + height);
                return true;
            }
        }

        bounds = default;
        return false;
    }

    private static bool TryReadPoint(AiGraphNodeDto node, out (double X, double Y) point)
    {
        point = default;
        if (node.Extra is null)
        {
            return false;
        }

        foreach (string key in new[] { "position", "center", "pos" })
        {
            if (!TryGetExtraProperty(node.Extra, key, out JsonElement value))
            {
                continue;
            }

            if (value.ValueKind == JsonValueKind.Array)
            {
                double[] values = value.EnumerateArray()
                    .Select(ReadNullableDouble)
                    .Where(number => number is not null)
                    .Select(number => number!.Value)
                    .Take(2)
                    .ToArray();

                if (values.Length >= 2)
                {
                    point = (values[0], values[1]);
                    return true;
                }
            }

            if (value.ValueKind == JsonValueKind.Object
                && TryReadObjectDouble(value, out double x, "x", "cx", "center_x")
                && TryReadObjectDouble(value, out double y, "y", "cy", "center_y"))
            {
                point = (x, y);
                return true;
            }
        }

        return false;
    }

    private static (double Width, double Height) ReadSize(AiGraphNodeDto node)
    {
        double width = DefaultNodeSize;
        double height = DefaultNodeSize;

        if (node.Extra is null)
        {
            return (width, height);
        }

        foreach (string key in new[] { "size", "dimensions" })
        {
            if (!TryGetExtraProperty(node.Extra, key, out JsonElement value))
            {
                continue;
            }

            if (value.ValueKind == JsonValueKind.Array)
            {
                double[] values = value.EnumerateArray()
                    .Select(ReadNullableDouble)
                    .Where(number => number is not null)
                    .Select(number => number!.Value)
                    .Take(2)
                    .ToArray();

                if (values.Length >= 2)
                {
                    return (ResolveNodeSize(values[0]), ResolveNodeSize(values[1]));
                }
            }

            if (value.ValueKind == JsonValueKind.Object)
            {
                bool hasWidth = TryReadObjectDouble(value, out double objectWidth, "width", "w");
                bool hasHeight = TryReadObjectDouble(value, out double objectHeight, "height", "h");
                if (hasWidth || hasHeight)
                {
                    return (
                        ResolveNodeSize(hasWidth ? objectWidth : objectHeight),
                        ResolveNodeSize(hasHeight ? objectHeight : objectWidth));
                }
            }
        }

        if (TryGetExtraProperty(node.Extra, "width", out JsonElement widthValue)
            && TryReadDouble(widthValue, out double extraWidth))
        {
            width = ResolveNodeSize(extraWidth);
        }

        if (TryGetExtraProperty(node.Extra, "height", out JsonElement heightValue)
            && TryReadDouble(heightValue, out double extraHeight))
        {
            height = ResolveNodeSize(extraHeight);
        }

        return (width, height);
    }

    private static DiagramStyle BuildNodeStyle(string templateKey)
    {
        string stroke = ResolveNodeStrokeColor(templateKey);

        return new DiagramStyle
        {
            Fill = "#17324D",
            Background = "#17324D",
            Stroke = stroke,
            Foreground = "#E8F6FF",
            BorderBrush = stroke,
            StrokeWidth = 2.5d,
            BorderThickness = 1.5d
        };
    }

    private static AiGraphNodeMapping ResolveNodeMapping(AiGraphNodeDto node)
    {
        if (DiagramSymbolAliasMapper.TryResolve(GetNodeMappingCandidates(node), out DiagramSymbolAliasResolution alias))
        {
            return new AiGraphNodeMapping(alias.TemplateKey, alias.SymbolAssetKey, alias.NodeType);
        }

        string category = NormalizeLookupToken(node.Category);
        string type = NormalizeLookupToken(node.Type);
        string tag = NormalizeLookupToken(node.Tag);
        string name = NormalizeLookupToken(TryGetExtraString(node, "name", "label", "class_final", "class_text"));
        string tagPrefix = ExtractAlphaPrefix(tag);
        string typePrefix = ExtractAlphaPrefix(type);
        string namePrefix = ExtractAlphaPrefix(name);

        if (IsTank(category, type, name, tagPrefix, namePrefix))
        {
            return new AiGraphNodeMapping("tank", string.Empty, "tank");
        }

        if (IsValve(category, type, name, tagPrefix, typePrefix, namePrefix))
        {
            return new AiGraphNodeMapping("valve", string.Empty, "valve");
        }

        if (IsPump(category, type, name, tag, tagPrefix, namePrefix))
        {
            return new AiGraphNodeMapping("pump", string.Empty, "pump");
        }

        if (IsInstrument(category, type, name, tagPrefix, typePrefix, namePrefix))
        {
            return new AiGraphNodeMapping("instrument", ResolveInstrumentAssetKey(tagPrefix, typePrefix, namePrefix), "instrument");
        }

        if (IsAlarm(category, type, name))
        {
            return new AiGraphNodeMapping("alarm", CommonSensorAssetKey, "alarm");
        }

        if (IsEquipment(category, type, name))
        {
            return new AiGraphNodeMapping("equipment", ExternalUnitAssetKey, "equipment");
        }

        if (IsDrainLike(tag))
        {
            return new AiGraphNodeMapping("drain", DrainBoxAssetKey, "equipment");
        }

        if (IsFitting(category, type, name))
        {
            return new AiGraphNodeMapping("fitting", string.Empty, "fitting");
        }

        return new AiGraphNodeMapping("unknown", string.Empty, "unknown");
    }

    private static bool IsTextOnlyNode(AiGraphNodeDto node)
    {
        return IsTextOnlyToken(node.Type)
            || IsTextOnlyToken(node.Category)
            || HasAnyTextOnlyToken(node, "source", "kind", "role", "node_type", "object_type")
            || (HasTextMatchEvidence(node) && IsTextMatchPromotedSymbol(node));
    }

    private static bool IsTextOnlyToken(string? value)
    {
        string key = NormalizeLookupToken(value);
        return key is "TEXT"
            or "OCR"
            or "OCRTEXT"
            or "LABEL"
            or "LABELTEXT"
            or "ANNOTATION"
            or "NOTE"
            or "TEXTBOX"
            or "TEXTBLOCK"
            or "TEXTSYMBOL"
            or "DANGLINGTEXT"
            or "DANGLINGTEXTSYMBOL";
    }

    private static bool HasTextMatchEvidence(AiGraphNodeDto node)
    {
        if (HasAnyTextEvidenceToken(node, "source", "kind", "role", "rule", "stage"))
        {
            return true;
        }

        if (node.Extra is not null
            && TryGetExtraProperty(node.Extra, "class_evidence", out JsonElement evidence))
        {
            return HasTextEvidence(evidence);
        }

        return false;
    }

    private static bool HasAnyTextOnlyToken(AiGraphNodeDto node, params string[] keys)
    {
        foreach (string key in keys)
        {
            if (IsTextOnlyToken(TryGetExtraString(node, key)))
            {
                return true;
            }
        }

        return false;
    }

    private static bool HasAnyTextEvidenceToken(AiGraphNodeDto node, params string[] keys)
    {
        foreach (string key in keys)
        {
            if (IsTextEvidenceToken(TryGetExtraString(node, key)))
            {
                return true;
            }
        }

        return false;
    }

    private static bool HasTextEvidence(JsonElement value)
    {
        if (value.ValueKind == JsonValueKind.Object)
        {
            if (TryReadObjectString(value, out string textMatch, "text_match", "textMatch")
                && !string.IsNullOrWhiteSpace(textMatch))
            {
                return true;
            }

            if (TryReadObjectString(value, out string rule, "rule", "source", "stage")
                && IsTextEvidenceToken(rule))
            {
                return true;
            }
        }

        if (value.ValueKind == JsonValueKind.String)
        {
            return IsTextEvidenceToken(value.GetString());
        }

        return false;
    }

    private static bool TryReadObjectString(JsonElement value, out string text, params string[] keys)
    {
        foreach (string key in keys)
        {
            if (TryGetProperty(value, key, out JsonElement property))
            {
                text = property.ValueKind == JsonValueKind.String
                    ? property.GetString() ?? string.Empty
                    : property.ToString();
                return true;
            }
        }

        text = string.Empty;
        return false;
    }

    private static bool IsTextEvidenceToken(string? value)
    {
        string key = NormalizeLookupToken(value);
        return key.Contains("TEXT", StringComparison.Ordinal)
            || key.Contains("OCR", StringComparison.Ordinal);
    }

    private static bool IsTextMatchPromotedSymbol(AiGraphNodeDto node)
    {
        foreach (string? candidate in GetPrimaryClassificationCandidates(node))
        {
            string key = NormalizeLookupToken(candidate);
            if (string.IsNullOrWhiteSpace(key))
            {
                continue;
            }

            if (IsGenericOrPressureToken(key))
            {
                return true;
            }

            if (DiagramSymbolAliasMapper.TryResolve(candidate, out _))
            {
                return false;
            }
        }

        return IsGenericOrPressureToken(NormalizeLookupToken(node.Type))
            || IsGenericOrPressureToken(NormalizeLookupToken(TryGetExtraString(node, "template_key", "templateKey")));
    }

    private static IEnumerable<string?> GetPrimaryClassificationCandidates(AiGraphNodeDto node)
    {
        yield return TryGetExtraString(node, "class_final");
        yield return TryGetExtraString(node, "fine_class");
        yield return TryGetExtraString(node, "class_name");
        yield return TryGetExtraString(node, "symbol_type");
        yield return TryGetExtraString(node, "class_text");
        yield return TryGetExtraString(node, "class");
    }

    private static bool IsGenericOrPressureToken(string key)
    {
        return key is "SYMBOL" or "GENERIC" or "UNKNOWN" or "PRESSURETRANSMITTER" or "PRESSURETRANSMITTERNOALARM" or "PT"
            || key.Contains("PRESSURETRANSMITTER", StringComparison.Ordinal)
            || (key.Contains("PRESSURE", StringComparison.Ordinal) && key.Contains("TRANSMITTER", StringComparison.Ordinal));
    }

    private static IEnumerable<string?> GetNodeMappingCandidates(AiGraphNodeDto node)
    {
        yield return TryGetExtraString(node, "class_final");
        yield return TryGetExtraString(node, "class_hint");
        yield return TryGetExtraString(node, "class_image");
        yield return TryGetExtraString(node, "class_text");
        yield return TryGetExtraString(node, "class");
        yield return node.Type;
        yield return node.Category;
        yield return node.Tag;
        yield return TryGetExtraString(node, "name");
        yield return TryGetExtraString(node, "label");
    }

    private static bool IsTank(string category, string type, string name, string tagPrefix, string namePrefix)
    {
        return ContainsAny(category, "TANK", "TK")
            || ContainsAny(type, "TANK")
            || ContainsAny(name, "TANK")
            || tagPrefix is "TK"
            || namePrefix is "TK";
    }

    private static bool IsValve(string category, string type, string name, string tagPrefix, string typePrefix, string namePrefix)
    {
        return ContainsAny(category, "VALVE")
            || ContainsAny(type, "VALVE")
            || ContainsAny(name, "VALVE")
            || IsAny(tagPrefix, "ACV", "FCV", "TOV", "BV", "XV", "AV", "MV", "CV", "FV", "LV", "SV", "HV")
            || IsAny(typePrefix, "ACV", "FCV", "TOV", "BV", "XV", "AV", "MV", "CV", "FV", "LV", "SV", "HV")
            || IsAny(namePrefix, "ACV", "FCV", "TOV", "BV", "XV", "AV", "MV", "CV", "FV", "LV", "SV", "HV");
    }

    private static bool IsPump(string category, string type, string name, string tag, string tagPrefix, string namePrefix)
    {
        return ContainsAny(category, "PUMP")
            || ContainsAny(type, "PUMP")
            || ContainsAny(name, "PUMP")
            || tag is "P" or "PMP"
            || tagPrefix is "PMP"
            || namePrefix is "PMP";
    }

    private static bool IsInstrument(string category, string type, string name, string tagPrefix, string typePrefix, string namePrefix)
    {
        return ContainsAny(category, "INSTRUMENT", "INSTR")
            || ContainsAny(type, "INSTRUMENT", "INSTR")
            || ContainsAny(name, "INSTRUMENT", "INSTR")
            || IsInstrumentPrefix(tagPrefix)
            || IsInstrumentPrefix(typePrefix)
            || IsInstrumentPrefix(namePrefix);
    }

    private static bool IsEquipment(string category, string type, string name)
    {
        return ContainsAny(category, "EQUIPMENT", "EQUIP")
            || ContainsAny(type, "EQUIPMENT", "EQUIP")
            || ContainsAny(name, "EQUIPMENT", "EQUIP");
    }

    private static bool IsAlarm(string category, string type, string name)
    {
        return ContainsAny(category, "ALARM")
            || ContainsAny(type, "ALARM")
            || ContainsAny(name, "ALARM");
    }

    private static bool IsFitting(string category, string type, string name)
    {
        return ContainsAny(category, "FITTING", "FITT")
            || ContainsAny(type, "FITTING", "FITT")
            || ContainsAny(name, "FITTING", "FITT");
    }

    private static bool IsInstrumentPrefix(string prefix)
    {
        return IsAny(
            prefix,
            "PT",
            "TT",
            "TI",
            "FI",
            "FT",
            "LT",
            "LIC",
            "FIC",
            "TIC",
            "PI",
            "TE",
            "FS",
            "LS",
            "LA",
            "LI",
            "FE",
            "FIT",
            "LIT",
            "PIT",
            "AIT",
            "AT",
            "DP",
            "DR",
            "FA",
            "LKS");
    }

    private static string ResolveInstrumentAssetKey(string tagPrefix, string typePrefix, string namePrefix)
    {
        string prefix = FirstNotEmpty(tagPrefix, typePrefix, namePrefix) ?? string.Empty;

        if (IsAny(prefix, "PT", "PI", "PIT", "DP"))
        {
            return PressureAssetKey;
        }

        if (IsAny(prefix, "TT", "TI", "TIC", "TE"))
        {
            return TemperatureAssetKey;
        }

        if (IsAny(prefix, "FT", "FI", "FIC", "FE", "FIT", "FS", "FA"))
        {
            return FlowMeterAssetKey;
        }

        return CommonSensorAssetKey;
    }

    private static bool IsDrainLike(string value)
    {
        return ContainsAny(value, "DRAIN");
    }

    private static bool ContainsAny(string value, params string[] needles)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return false;
        }

        return needles.Any(needle => value.Contains(needle, StringComparison.Ordinal));
    }

    private static bool IsAny(string value, params string[] expected)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return false;
        }

        return expected.Contains(value, StringComparer.Ordinal);
    }

    private static string? TryGetExtraString(AiGraphNodeDto node, params string[] keys)
    {
        if (node.Extra is null)
        {
            return null;
        }

        foreach (string key in keys)
        {
            if (TryGetExtraProperty(node.Extra, key, out JsonElement value))
            {
                string? text = value.ValueKind == JsonValueKind.String
                    ? value.GetString()
                    : value.ValueKind is JsonValueKind.Number or JsonValueKind.True or JsonValueKind.False
                        ? value.ToString()
                        : null;

                if (!string.IsNullOrWhiteSpace(text))
                {
                    return text;
                }
            }
        }

        return null;
    }

    private static bool TryGetExtraProperty(
        IReadOnlyDictionary<string, JsonElement> extra,
        string key,
        out JsonElement value)
    {
        if (extra.TryGetValue(key, out value))
        {
            return true;
        }

        foreach (KeyValuePair<string, JsonElement> item in extra)
        {
            if (string.Equals(item.Key, key, StringComparison.OrdinalIgnoreCase))
            {
                value = item.Value;
                return true;
            }
        }

        value = default;
        return false;
    }

    private static bool TryReadObjectDouble(JsonElement value, out double number, params string[] keys)
    {
        foreach (string key in keys)
        {
            if (TryGetProperty(value, key, out JsonElement property)
                && TryReadDouble(property, out number))
            {
                return true;
            }
        }

        number = default;
        return false;
    }

    private static bool TryGetProperty(JsonElement value, string key, out JsonElement property)
    {
        if (value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out property))
        {
            return true;
        }

        if (value.ValueKind == JsonValueKind.Object)
        {
            foreach (JsonProperty candidate in value.EnumerateObject())
            {
                if (string.Equals(candidate.Name, key, StringComparison.OrdinalIgnoreCase))
                {
                    property = candidate.Value;
                    return true;
                }
            }
        }

        property = default;
        return false;
    }

    private static double? ReadNullableDouble(JsonElement value)
    {
        return TryReadDouble(value, out double number) ? number : null;
    }

    private static bool TryReadDouble(JsonElement value, out double number)
    {
        if (value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out number) && IsFinite(number))
        {
            return true;
        }

        if (value.ValueKind == JsonValueKind.String
            && double.TryParse(value.GetString(), out number)
            && IsFinite(number))
        {
            return true;
        }

        number = default;
        return false;
    }

    private static bool IsValidSegment(DiagramSegment segment)
    {
        return IsFinite(segment.X1)
            && IsFinite(segment.Y1)
            && IsFinite(segment.X2)
            && IsFinite(segment.Y2)
            && (Math.Abs(segment.X1 - segment.X2) > double.Epsilon
                || Math.Abs(segment.Y1 - segment.Y2) > double.Epsilon);
    }

    private static bool IsFinite(double value)
    {
        return !double.IsNaN(value) && !double.IsInfinity(value);
    }

    private static string NormalizeLookupToken(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return string.Empty;
        }

        string normalized = value.Trim().Replace("value", "valve", StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace("[similar]", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace("(similar)", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace("similar", string.Empty, StringComparison.OrdinalIgnoreCase);

        return new string(normalized
            .Trim()
            .Where(char.IsLetterOrDigit)
            .Select(char.ToUpperInvariant)
            .ToArray());
    }

    private static string ExtractAlphaPrefix(string value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return string.Empty;
        }

        return new string(value.TakeWhile(char.IsLetter).ToArray());
    }

    private static string NormalizeTemplateKey(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return "symbol";
        }

        // AI category/type 값을 렌더러가 지원하는 템플릿 키로 정규화한다.
        // 알 수 없는 값은 도면 렌더링이 깨지지 않도록 기본 symbol로 처리한다.
        string normalized = value.Trim().ToLowerInvariant();

        if (normalized.Contains("valve", StringComparison.Ordinal)
            || normalized is "v" or "xv" or "av")
        {
            return "valve";
        }

        if (normalized.Contains("tank", StringComparison.Ordinal)
            || normalized.StartsWith("tk", StringComparison.Ordinal))
        {
            return "tank";
        }

        if (normalized.Contains("pump", StringComparison.Ordinal)
            || normalized is "p")
        {
            return "pump";
        }

        if (normalized.Contains("equipment", StringComparison.Ordinal)
            || normalized.Contains("equip", StringComparison.Ordinal))
        {
            return "equipment";
        }

        if (normalized.Contains("instrument", StringComparison.Ordinal)
            || normalized.Contains("instr", StringComparison.Ordinal))
        {
            return "instrument";
        }

        return normalized switch
        {
            "symbol" => "symbol",
            "unknown" => "unknown",
            _ => "symbol"
        };
    }

    private static string ResolveNodeStateColor(string templateKey, bool? essential)
    {
        if (essential == true)
        {
            return "#22C55E";
        }

        return templateKey switch
        {
            "tank" => "#2DD681",
            "pump" => "#FF6B5F",
            "valve" => "#36D6FF",
            "instrument" => "#60A5FA",
            "equipment" => "#C4B5FD",
            "alarm" => "#F9A8D4",
            _ => "#9CA3AF"
        };
    }

    private static string ResolveNodeStrokeColor(string templateKey)
    {
        return templateKey switch
        {
            "tank" => "#A7D8F0",
            "pump" => "#8FD8F5",
            "valve" => "#B9E7F8",
            "equipment" => "#C4B5FD",
            "instrument" => "#F9A8D4",
            "alarm" => "#F9A8D4",
            "fitting" => "#D8B4FE",
            _ => "#9ACBE1"
        };
    }

    private static string ResolveEdgeColor(AiGraphEdgeDto edge)
    {
        string status = FirstNotEmpty(edge.GroupStatus, edge.Status)?.Trim().ToLowerInvariant() ?? string.Empty;

        return status switch
        {
            "group_full" or "full" or "connected" => "#22C55E",
            "group_partial" or "partial" => "#F59E0B",
            "group_orphan" or "orphan" => "#EF4444",
            _ => "#9CA3AF"
        };
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }

    private static string? ToDisplayValue(System.Text.Json.JsonElement? value)
    {
        if (value is null || value.Value.ValueKind == System.Text.Json.JsonValueKind.Null)
        {
            return null;
        }

        return value.Value.ValueKind == System.Text.Json.JsonValueKind.String
            ? value.Value.GetString()
            : value.Value.ToString();
    }

    private readonly record struct AiGraphRawBounds(double X1, double Y1, double X2, double Y2);

    private readonly record struct AiGraphNodeBounds(double X, double Y, double Width, double Height);

    private sealed record AiGraphNodeMapping(string TemplateKey, string SymbolAssetKey, string NodeType);
}
