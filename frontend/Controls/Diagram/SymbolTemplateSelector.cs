using System;
using System.Windows;
using System.Windows.Controls;
using frontend.ViewModels.Diagram;

namespace frontend.Controls.Diagram;

public sealed class SymbolTemplateSelector : DataTemplateSelector
{
    public DataTemplate? TankTemplate { get; set; }

    public DataTemplate? ValveTemplate { get; set; }

    public DataTemplate? PumpTemplate { get; set; }

    public DataTemplate? AssetImageTemplate { get; set; }

    public DataTemplate? DefaultTemplate { get; set; }

    public override DataTemplate? SelectTemplate(object item, DependencyObject container)
    {
        if (item is not DiagramNodeViewModel node)
        {
            return DefaultTemplate;
        }

        string key = $"{node.SymbolAssetKey} {node.TemplateKey} {node.NodeType}"
            .Trim()
            .ToLowerInvariant()
            .Replace("value", "valve", StringComparison.Ordinal);

        if (key.Contains("tank", StringComparison.Ordinal))
        {
            return TankTemplate ?? DefaultTemplate;
        }

        if (key.Contains("valve", StringComparison.Ordinal))
        {
            return ValveTemplate ?? DefaultTemplate;
        }

        if (key.Contains("pump", StringComparison.Ordinal))
        {
            return PumpTemplate ?? DefaultTemplate;
        }

        if (node.HasAssetImage)
        {
            return AssetImageTemplate ?? DefaultTemplate;
        }

        return DefaultTemplate;
    }
}
