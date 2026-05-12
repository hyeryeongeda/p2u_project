using System;
using System.Globalization;
using System.Text.Json;

namespace frontend.Services.Analysis;

public static class DrawingProgressNormalizer
{
    public static int? Normalize(JsonElement? value)
    {
        if (value is null)
        {
            return null;
        }

        return Normalize(value.Value);
    }

    public static int? Normalize(JsonElement value)
    {
        return value.ValueKind switch
        {
            JsonValueKind.Number => value.TryGetDouble(out double number) ? Normalize(number) : null,
            JsonValueKind.String => Normalize(value.GetString()),
            _ => null
        };
    }

    public static int? Normalize(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        return double.TryParse(value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out double number)
            ? Normalize(number)
            : null;
    }

    public static int NormalizeOrDefault(JsonElement? value, int fallback = 0)
    {
        return Normalize(value) ?? fallback;
    }

    public static int NormalizeOrDefault(double? value, int fallback = 0)
    {
        return value.HasValue ? Normalize(value.Value) : fallback;
    }

    public static int Normalize(double value)
    {
        if (double.IsNaN(value) || double.IsInfinity(value))
        {
            return 0;
        }

        double percent = value > 0d && value <= 1d
            ? value * 100d
            : value;

        return Math.Clamp((int)Math.Round(percent, MidpointRounding.AwayFromZero), 0, 100);
    }
}
