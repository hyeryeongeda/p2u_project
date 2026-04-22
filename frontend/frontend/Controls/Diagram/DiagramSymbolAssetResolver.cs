using System;
using System.IO;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using frontend.Models.Diagram;

namespace frontend.Controls.Diagram;

internal static class DiagramSymbolAssetResolver
{
    private const string DiagramSymbolRoot = "Assets/DiagramSymbols/";
    private const string Tank1Prefix = "\uD0F1\uD06C1";

    public static ImageSource? ResolveNodeImage(DiagramNode node)
    {
        ArgumentNullException.ThrowIfNull(node);

        string? relativePath = ResolveRelativePath(node);
        if (string.IsNullOrWhiteSpace(relativePath))
        {
            return null;
        }

        try
        {
            Uri assetUri = new($"pack://application:,,,/{DiagramSymbolRoot}{relativePath}", UriKind.Absolute);
            BitmapImage image = new();
            image.BeginInit();
            image.CacheOption = BitmapCacheOption.OnLoad;
            image.UriSource = assetUri;
            image.EndInit();
            image.Freeze();
            return image;
        }
        catch (IOException)
        {
            return null;
        }
        catch (InvalidOperationException)
        {
            return null;
        }
        catch (NotSupportedException)
        {
            return null;
        }
        catch (UriFormatException)
        {
            return null;
        }
    }

    private static string? ResolveRelativePath(DiagramNode node)
    {
        return TryNormalizeAssetPath(node.SymbolAssetKey)
            ?? TryNormalizeAssetPath(node.TemplateKey)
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
        string kind = FirstNotEmpty(node.TemplateKey, node.Type).Trim().ToLowerInvariant();

        if (kind.Contains("tank", StringComparison.Ordinal))
        {
            return $"Tanks/{Tank1Prefix}_{ResolveTankSize(node)}.png";
        }

        if (kind.Contains("valve", StringComparison.Ordinal))
        {
            return $"Valves/Valve_{ResolveOrientation(node)}_{ResolveValveColor(node)}.png";
        }

        if (kind.Contains("pump", StringComparison.Ordinal))
        {
            return $"Pumps/Pump_{ResolveOrientation(node)}_{ResolvePumpColor(node)}.png";
        }

        return null;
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
