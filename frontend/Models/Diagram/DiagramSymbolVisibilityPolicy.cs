using System.Collections.Generic;
using System.Linq;

namespace frontend.Models.Diagram;

internal static class DiagramSymbolVisibilityPolicy
{
    public static bool ShouldRender(DiagramNode node)
    {
        return node.IsVisible && !IsOtherSymbol(node.Type, node.TemplateKey, node.SymbolAssetKey, node.Label);
    }

    public static bool IsOtherSymbol(IEnumerable<string?> candidates)
    {
        return candidates.Any(IsOtherSymbol);
    }

    public static bool IsOtherSymbol(params string?[] candidates)
    {
        return candidates.Any(IsOtherSymbol);
    }

    public static bool IsOtherSymbolAliasKey(string normalizedAliasKey)
    {
        return normalizedAliasKey is "other" or "othersymbol" or "symbolother";
    }

    private static bool IsOtherSymbol(string? value)
    {
        string key = DiagramSymbolAliasMapper.NormalizeAliasKey(value);
        return IsOtherSymbolAliasKey(key);
    }
}
