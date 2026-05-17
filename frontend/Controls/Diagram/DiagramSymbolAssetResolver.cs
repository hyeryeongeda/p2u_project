using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using frontend.Models.Diagram;

namespace frontend.Controls.Diagram;

internal static class DiagramSymbolAssetResolver
{
    private const string DiagramSymbolRoot = "Assets/DiagramSymbols/";
    private const string Tank1Prefix = "Tank1";
    private const string Tank2Prefix = "Tank2";
    private const string FallbackSymbolPath = "Sensors/CommonSensor.png";

    // 같은 심볼이 도면에 수백 번 등장해도 디코딩은 한 번만. BitmapImage 는 Freeze 후 cross-thread 안전.
    // 실패한 path 는 null 캐시로 저장 — 반복 예외 비용 회피. ConcurrentDictionary 는 null 값 지원.
    private static readonly ConcurrentDictionary<string, ImageSource?> s_imageCache = new(StringComparer.Ordinal);

    private static readonly IReadOnlyDictionary<string, string> s_exactAssetAliases =
        new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["arrowblueleft"] = "Arrows/arrow_blue_left.png",
            ["arrowblueright"] = "Arrows/arrow_blue_right.png",
            ["arrowgrayleft"] = "Arrows/arrow_gray_left.png",
            ["arrowgrayright"] = "Arrows/arrow_gray_right.png",
            ["arrowpinkleft"] = "Arrows/arrow_pink_left.png",
            ["arrowpinkright"] = "Arrows/arrow_pink_right.png",
            ["arrowyellowleft"] = "Arrows/arrow_yellow_left.png",
            ["arrowyellowright"] = "Arrows/arrow_yellow_right.png",
            ["flowleft"] = "Arrows/Flow_left.png",
            ["flowright"] = "Arrows/Flow_right.png",
            ["filter2"] = "Filters/Filter_2.png",
            ["filter3"] = "Filters/Filter_3.png",
            ["bubblecutter"] = "Mixers/BubbleCutter_h_gray.png",
            ["inlinemixer"] = "Mixers/InlineMixer.png",
            ["drainbox"] = "Panels/DrainBox.png",
            ["commonsensor"] = "Sensors/CommonSensor.png",
            ["concentrator"] = "Sensors/ConcentrationInstrument.png",
            ["concentrationinstrument"] = "Sensors/ConcentrationInstrument.png",
            ["flowmeter"] = "Sensors/FlowMeter.png",
            ["pressure"] = "Sensors/Pressure.png",
            ["temperature"] = "Sensors/Temperature.png",
            ["cell"] = "Units/CELL.png",
            ["cella"] = "Units/CELL_A.png",
            ["cellc"] = "Units/CELL_C.png",
            ["chiller"] = "Units/Chiller.png",
            ["condenser"] = "Units/CONDENSER.png",
            ["externalunit"] = "Units/ExternalUnit.png",
            ["valve3way"] = "Valves/Valve_3way.png",
            ["3wayvalve"] = "Valves/Valve_3way.png",
            ["threewayvalve"] = "Valves/Valve_3way.png",
            ["valve4way"] = "Valves/Valve_4way.png",
            ["4wayvalve"] = "Valves/Valve_4way.png",
            ["fourwayvalve"] = "Valves/Valve_4way.png"
        };

    public static ImageSource? ResolveNodeImage(DiagramNode node)
    {
        ArgumentNullException.ThrowIfNull(node);

        string? relativePath = ResolveRelativePath(node);
        if (string.IsNullOrWhiteSpace(relativePath))
        {
            return null;
        }

        return s_imageCache.GetOrAdd(relativePath, LoadImageFromPack);
    }

    private static ImageSource? LoadImageFromPack(string relativePath)
    {
        try
        {
            Uri assetUri = new($"pack://application:,,,/{DiagramSymbolRoot}{relativePath}", UriKind.Absolute);
            BitmapImage image = new();
            image.BeginInit();
            image.CacheOption = BitmapCacheOption.OnLoad;
            // 도면 심볼은 viewport 에서 보통 16~96px 크기로 표시됨. 원본 png 가 200~500px 일 수 있어
            // 디코드 시 미리 다운샘플하면 메모리 + 디코드 시간 절감. 96px 면 zoom-in 2x 까지도 안 깨짐.
            image.DecodePixelWidth = 96;
            image.UriSource = assetUri;
            image.EndInit();
            image.Freeze();
            return image;
        }
        catch (IOException) { return null; }
        catch (InvalidOperationException) { return null; }
        catch (NotSupportedException) { return null; }
        catch (UriFormatException) { return null; }
        catch (System.Windows.Markup.XamlParseException) { return null; }
    }

    private static string? ResolveRelativePath(DiagramNode node)
    {
        return TryNormalizeAssetPath(node.SymbolAssetKey)
            ?? TryNormalizeAssetPath(node.TemplateKey)
            ?? TryResolveNamedAsset(node.SymbolAssetKey, node)
            ?? TryResolveNamedAsset(node.TemplateKey, node)
            ?? TryResolveNamedAsset(node.Type, node)
            ?? ResolveFallbackPath(node);
    }

    private static string? TryNormalizeAssetPath(string? key)
    {
        if (string.IsNullOrWhiteSpace(key))
        {
            return null;
        }

        string normalized = key.Trim().Replace('\\', '/');
        normalized = normalized.Replace("pack://application:,,,/", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.TrimStart('/');

        if (normalized.StartsWith(DiagramSymbolRoot, StringComparison.OrdinalIgnoreCase))
        {
            normalized = normalized[DiagramSymbolRoot.Length..];
        }
        else if (normalized.StartsWith("DiagramSymbols/", StringComparison.OrdinalIgnoreCase))
        {
            normalized = normalized["DiagramSymbols/".Length..];
        }

        bool looksLikePath = normalized.Contains('/', StringComparison.Ordinal)
            || normalized.EndsWith(".png", StringComparison.OrdinalIgnoreCase);

        if (!looksLikePath)
        {
            return null;
        }

        if (normalized.EndsWith(".png", StringComparison.OrdinalIgnoreCase))
        {
            return normalized;
        }

        if (normalized.EndsWith(".svg", StringComparison.OrdinalIgnoreCase))
        {
            return $"{normalized[..^4]}.png";
        }

        return $"{normalized}.png";
    }

    private static string? ResolveFallbackPath(DiagramNode node)
    {
        string kind = FirstNotEmpty(node.SymbolAssetKey, node.TemplateKey, node.Type)
            .Trim()
            .ToLowerInvariant()
            // Legacy/direct scene nodes can bypass the alias mapper and still carry the BE "Value" typo.
            .Replace("value", "valve", StringComparison.Ordinal);

        if (kind.Contains("tank", StringComparison.Ordinal))
        {
            return $"Tanks/{ResolveTankPrefix(kind)}_{ResolveTankSize(node)}.png";
        }

        if (kind.Contains("valve", StringComparison.Ordinal))
        {
            return $"Valves/Valve_{ResolveOrientation(node)}_{ResolveValveColor(node)}.png";
        }

        if (kind.Contains("pump", StringComparison.Ordinal))
        {
            return $"Pumps/Pump_{ResolveOrientation(node)}_{ResolvePumpColor(node)}.png";
        }

        if (kind.Contains("unknown", StringComparison.Ordinal)
            || kind.Contains("symbol", StringComparison.Ordinal))
        {
            return FallbackSymbolPath;
        }

        return null;
    }

    private static string? TryResolveNamedAsset(string? key, DiagramNode node)
    {
        if (string.IsNullOrWhiteSpace(key))
        {
            return null;
        }

        string normalized = NormalizeAssetLookupKey(key);

        if (s_exactAssetAliases.TryGetValue(normalized, out string? exactPath))
        {
            return exactPath;
        }

        if (normalized.Contains("flow", StringComparison.Ordinal)
            && normalized.Contains("left", StringComparison.Ordinal))
        {
            return "Arrows/Flow_left.png";
        }

        if (normalized.Contains("flow", StringComparison.Ordinal)
            && normalized.Contains("right", StringComparison.Ordinal))
        {
            return "Arrows/Flow_right.png";
        }

        if (normalized.Contains("arrow", StringComparison.Ordinal))
        {
            return ResolveArrowPath(normalized);
        }

        if (normalized.Contains("cooler", StringComparison.Ordinal))
        {
            return $"Coolers/Cooler_{ResolveOrientation(node)}.png";
        }

        if (normalized.Contains("filter3", StringComparison.Ordinal))
        {
            return "Filters/Filter_3.png";
        }

        if (normalized.Contains("filter2", StringComparison.Ordinal))
        {
            return "Filters/Filter_2.png";
        }

        if (normalized.Contains("filter", StringComparison.Ordinal))
        {
            return "Filters/Filter.png";
        }

        if (normalized.Contains("heater", StringComparison.Ordinal))
        {
            return $"Heaters/Heater_{ResolveOrientation(node)}_{ResolveBinaryAssetColor(node)}.png";
        }

        if (normalized.Contains("bubblecutter", StringComparison.Ordinal))
        {
            return $"Mixers/BubbleCutter_{ResolveOrientation(node)}_{ResolveTernaryAssetColor(node)}.png";
        }

        if (normalized.Contains("mixer", StringComparison.Ordinal))
        {
            return "Mixers/InlineMixer.png";
        }

        if (normalized.Contains("drain", StringComparison.Ordinal)
            || normalized.Contains("panel", StringComparison.Ordinal))
        {
            return "Panels/DrainBox.png";
        }

        if (normalized.Contains("concentrator", StringComparison.Ordinal)
            || normalized.Contains("concentrationinstrument", StringComparison.Ordinal))
        {
            return "Sensors/ConcentrationInstrument.png";
        }

        if (normalized.Contains("concentrationgauge", StringComparison.Ordinal))
        {
            return ResolveConcentrationGaugePath(node);
        }

        if (normalized.Contains("flowmeter", StringComparison.Ordinal))
        {
            return "Sensors/FlowMeter.png";
        }

        if (normalized.Contains("pressure", StringComparison.Ordinal))
        {
            return "Sensors/Pressure.png";
        }

        if (normalized.Contains("temperature", StringComparison.Ordinal)
            || normalized.Contains("tempsensor", StringComparison.Ordinal))
        {
            return "Sensors/Temperature.png";
        }

        if (normalized.Contains("sensor", StringComparison.Ordinal)
            || normalized.Contains("gauge", StringComparison.Ordinal))
        {
            return "Sensors/CommonSensor.png";
        }

        if (normalized.Contains("externalunit", StringComparison.Ordinal))
        {
            return "Units/ExternalUnit.png";
        }

        if (normalized.Contains("condenser", StringComparison.Ordinal))
        {
            return "Units/CONDENSER.png";
        }

        if (normalized.Contains("chiller", StringComparison.Ordinal))
        {
            return "Units/Chiller.png";
        }

        if (normalized.Contains("cell", StringComparison.Ordinal))
        {
            return ResolveCellPath(normalized, node);
        }

        return null;
    }

    private static string ResolveArrowPath(string normalized)
    {
        string color = "gray";

        if (normalized.Contains("blue", StringComparison.Ordinal))
        {
            color = "blue";
        }
        else if (normalized.Contains("pink", StringComparison.Ordinal))
        {
            color = "pink";
        }
        else if (normalized.Contains("yellow", StringComparison.Ordinal))
        {
            color = "yellow";
        }

        string direction = normalized.Contains("left", StringComparison.Ordinal) ? "left" : "right";
        return $"Arrows/arrow_{color}_{direction}.png";
    }

    private static string ResolveConcentrationGaugePath(DiagramNode node)
    {
        double size = Math.Max(node.Width, node.Height);
        if (size >= 220d)
        {
            return "Sensors/ConcentrationGauge_l.png";
        }

        if (size >= 140d)
        {
            string color = TryParseColor(node.StateColor, out Color parsed) && parsed.B > parsed.R && parsed.B >= parsed.G
                ? "blue"
                : "gray";
            return $"Sensors/ConcentrationGauge_m_{color}.png";
        }

        return "Sensors/ConcentrationGauge_s.png";
    }

    private static string ResolveCellPath(string normalized, DiagramNode node)
    {
        if (normalized.Contains("cellc", StringComparison.Ordinal))
        {
            return "Units/CELL_C.png";
        }

        if (normalized.Contains("cella", StringComparison.Ordinal))
        {
            if (TryParseColor(node.StateColor, out Color parsed) && parsed.R >= 220 && parsed.G >= 100)
            {
                return "Units/CELL_A_orange.png";
            }

            return "Units/CELL_A.png";
        }

        return "Units/CELL.png";
    }

    private static string ResolveTankPrefix(string kind)
    {
        return kind.Contains("tank2", StringComparison.Ordinal)
            ? Tank2Prefix
            : Tank1Prefix;
    }

    private static string ResolveBinaryAssetColor(DiagramNode node)
    {
        if (IsAlarmState(node.AlarmState))
        {
            return "red";
        }

        return TryParseColor(node.StateColor, out Color color) && color.R > color.G && color.R > color.B
            ? "red"
            : "gray";
    }

    private static string ResolveTernaryAssetColor(DiagramNode node)
    {
        if (IsAlarmState(node.AlarmState))
        {
            return "red";
        }

        if (!TryParseColor(node.StateColor, out Color color))
        {
            return "gray";
        }

        if (color.R >= 235 && color.G >= 235 && color.B >= 235)
        {
            return "white";
        }

        return color.R > color.G && color.R > color.B ? "red" : "gray";
    }

    private static string NormalizeAssetLookupKey(string key)
    {
        string normalized = key.Trim().Replace('\\', '/');
        normalized = normalized.Replace("pack://application:,,,/", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace(DiagramSymbolRoot, string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace("DiagramSymbols/", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace(".png", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace(".svg", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace("value", "valve", StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace("[similar]", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace("(similar)", string.Empty, StringComparison.OrdinalIgnoreCase);
        normalized = normalized.Replace("similar", string.Empty, StringComparison.OrdinalIgnoreCase);

        return new string(normalized
            .Where(char.IsLetterOrDigit)
            .Select(char.ToLowerInvariant)
            .ToArray());
    }

    private static string ResolveTankSize(DiagramNode node)
    {
        double size = Math.Max(node.Width, node.Height);

        if (size >= 220d)
        {
            return "l";
        }

        if (size >= 140d)
        {
            return "m";
        }

        return "s";
    }

    private static string ResolveOrientation(DiagramNode node)
    {
        double normalizedRotation = NormalizeRotation(node.Rotation);

        if ((normalizedRotation >= 45d && normalizedRotation < 135d)
            || (normalizedRotation >= 225d && normalizedRotation < 315d))
        {
            return "v";
        }

        return node.Width < node.Height ? "v" : "h";
    }

    private static string ResolveValveColor(DiagramNode node)
    {
        if (IsAlarmState(node.AlarmState))
        {
            return string.Equals(node.AlarmState, "warning", StringComparison.OrdinalIgnoreCase) ? "orange" : "red";
        }

        return MapToValveColor(node.StateColor);
    }

    private static string ResolvePumpColor(DiagramNode node)
    {
        if (IsAlarmState(node.AlarmState))
        {
            return "red";
        }

        return MapToPumpColor(node.StateColor);
    }

    private static bool IsAlarmState(string? alarmState)
    {
        return !string.IsNullOrWhiteSpace(alarmState)
            && !string.Equals(alarmState, "normal", StringComparison.OrdinalIgnoreCase);
    }

    private static string MapToValveColor(string? value)
    {
        if (!TryParseColor(value, out Color color))
        {
            return "white";
        }

        if (color.R >= 235 && color.G >= 235 && color.B >= 235)
        {
            return "white";
        }

        if (color.R >= 220 && color.G >= 140)
        {
            return "orange";
        }

        if (color.R >= color.G && color.R >= color.B)
        {
            return "red";
        }

        if (color.G >= color.B)
        {
            return "green";
        }

        return "blue";
    }

    private static string MapToPumpColor(string? value)
    {
        if (!TryParseColor(value, out Color color))
        {
            return "gray";
        }

        return color.R > color.G && color.R > color.B ? "red" : "gray";
    }

    private static bool TryParseColor(string? value, out Color color)
    {
        if (!string.IsNullOrWhiteSpace(value))
        {
            try
            {
                object? converted = ColorConverter.ConvertFromString(value);
                if (converted is Color parsed)
                {
                    color = parsed;
                    return true;
                }
            }
            catch (FormatException)
            {
            }
            catch (NotSupportedException)
            {
            }
        }

        color = default;
        return false;
    }

    private static double NormalizeRotation(double rotation)
    {
        double normalized = rotation % 360d;
        return normalized < 0d ? normalized + 360d : normalized;
    }

    private static string FirstNotEmpty(params string[] values)
    {
        foreach (string value in values)
        {
            if (!string.IsNullOrWhiteSpace(value))
            {
                return value;
            }
        }

        return string.Empty;
    }
}
